"""Agentes de DEMOSTRACIÓN (AGENTES=demo) para recorrer el flujo mientras las reglas siguen bloqueadas.

NO usan las reglas de la analista: el motor de reglas, la comparación de nombres y las plantillas
reales dependen de la ronda 2 de preguntas. Sirven para probar el flujo, la interfaz y la bitácora
de punta a punta. Con estos agentes el modo queda forzado a «demo» (ver ``servicio.Contexto``), así
ninguna corrida se mezcla con la evaluación ni con la operación.

Datos: cuatro clientes inventados por el equipo, en memoria, con NIT de dígito verificador válido.
"""

from __future__ import annotations

from validacion.esquemas import (
    Borrador,
    CuentaDictamen,
    DatosSolicitud,
    Dictamen,
    Evidencia,
    Fuente,
    Registro,
    ResultadoReceptor,
    ResumenEscalamiento,
    TipoCaso,
    ValorConFuente,
)
from validacion.fuentes import buscar_por_cuenta, buscar_por_nit, normalizar_cuenta
from validacion.nit import calcular_digito_verificador
from validacion.redaccion import AjusteLLM, redactar_con_respaldo


def _nit(cuerpo: str) -> str:
    return f"{cuerpo}-{calcular_digito_verificador(cuerpo)}"


ARCHIVO_LISTA = "demo_lista_gris.xlsx"
ARCHIVO_GESTIONADORA = "demo_gestionadora.xlsx"

# (nombre, NIT, fecha de ingreso, comentario, [(cuenta castigada, estatus en la gestionadora o None)])
_CLIENTES = [
    ("ANDREA SOFIA MORALES PAIZ", _nit("5832107"), "14/02/2018", "", [("00051823470091234", "PAGADO")]),
    ("BRYAN ESTUARDO CHUN TOT", _nit("6419055"), "03/09/2016", "", [("00062384019357712", None)]),
    (
        "CLAUDIA REGINA SOTO YAX",
        _nit("7023418"),
        "22/11/2019",
        "PRESENTÓ FINIQUITO",
        [("00070355128846190", None)],
    ),
    # Pagos parciales: dos cuentas castigadas y solo una pagada → T3 con la cantidad pendiente (h10 #13).
    (
        "DIEGO ALEJANDRO PIRIR COJ",
        _nit("8145562"),
        "07/05/2017",
        "",
        [("00081273560028431", "PAGADO"), ("00081273560039902", None)],
    ),
    # Datos contradictorios: la lista dice PAGADO y la gestionadora no tiene el pago → se escala (h3 r9).
    (
        "ELENA BEATRIZ TZUL QUIEJ",
        _nit("9036271"),
        "10/10/2015",
        "PAGADO 15/03/2023",
        [("00090362714455018", None)],
    ),
]


def _registros() -> tuple[list[Registro], list[Registro]]:
    lista, gestionadora = [], []
    filas = [
        (nombre, nit, cuenta, ingreso, comentario, estatus)
        for nombre, nit, ingreso, comentario, cuentas in _CLIENTES
        for cuenta, estatus in cuentas
    ]
    for fila, (nombre, nit, cuenta, ingreso, comentario, estatus) in enumerate(filas, start=2):
        valores = {
            "nombre": nombre,
            "nit": nit,
            "cuenta": cuenta,
            "fecha_ingreso": ingreso,
            "comentarios": comentario,
        }
        lista.append(
            Registro(
                valores=valores, fuente=Fuente(origen="lista", archivo=ARCHIVO_LISTA, hoja="Hoja1", fila=fila)
            )
        )
        if estatus:
            pago = {
                "nit": nit,
                "cuenta": cuenta,
                "estatus": estatus,
                "fecha_pago": "15/06/2024" if estatus == "PAGADO" else "",
            }
            gestionadora.append(
                Registro(
                    valores=pago,
                    fuente=Fuente(
                        origen="gestionadora",
                        archivo=ARCHIVO_GESTIONADORA,
                        hoja="Hoja1",
                        fila=len(gestionadora) + 2,
                    ),
                )
            )
    return lista, gestionadora


LISTA, GESTIONADORA = _registros()
CLIENTES_DEMO = [(c[0], c[1]) for c in _CLIENTES]  # para la ayuda de la interfaz


def investigar(datos: DatosSolicitud) -> Evidencia:
    if datos.nit is None:
        return Evidencia()
    registros = buscar_por_nit(LISTA, datos.nit.valor)
    pagos = [p for r in registros for p in buscar_por_cuenta(GESTIONADORA, r.valores["cuenta"])]
    return Evidencia(registros_lista=registros, pagos=pagos)


def _valor(registro: Registro, campo: str) -> ValorConFuente:
    fuente = registro.fuente.model_copy(update={"columna": campo})
    return ValorConFuente(valor=registro.valores[campo], fuente=fuente)


def dictaminar(datos: DatosSolicitud, evidencia: Evidencia, verificacion: str | None) -> Dictamen:
    if verificacion is not None:
        tipo = TipoCaso.T5 if verificacion == "valido" else TipoCaso.T6
        return Dictamen(
            tipo=tipo,
            reglas_aplicadas=["DEMO-verificacion"],
            justificacion=f"Verificación: {verificacion} (demo)",
        )
    if not evidencia.registros_lista:
        # h10 #11: si no aparece en la Lista Gris, se traslada al área correspondiente (no se escala).
        return Dictamen(
            tipo=TipoCaso.X,
            reglas_aplicadas=["DEMO-no-encontrado"],
            justificacion="No aparece en la lista de demostración por NIT: se traslada (demo)",
        )
    registro = evidencia.registros_lista[0]
    pagadas = {
        normalizar_cuenta(p.valores["cuenta"])
        for p in evidencia.pagos
        if p.valores["estatus"] in ("PAGADO", "CANCELADO")  # h10 #6: cancelado = pagado
    }
    # h10 #13: la decisión es por cuenta; solo se elimina si TODAS están pagadas.
    pendientes = [
        r for r in evidencia.registros_lista if normalizar_cuenta(r.valores["cuenta"]) not in pagadas
    ]
    comentario = registro.valores.get("comentarios", "").upper()
    if comentario.startswith("PAGADO") and pendientes:
        motivo = "Datos contradictorios: la lista dice PAGADO pero la gestionadora no registra el pago (demo)"
        return Dictamen(
            tipo=TipoCaso.E,
            reglas_aplicadas=["DEMO-datos-contradictorios"],
            justificacion=motivo,
            resumen_escalamiento=ResumenEscalamiento(
                motivo=motivo,
                reglas=["DEMO-datos-contradictorios"],
                evidencia=[_valor(registro, "comentarios")] + [_valor(r, "cuenta") for r in pendientes],
            ),
        )
    if not pendientes:
        return Dictamen(
            tipo=TipoCaso.T2,
            reglas_aplicadas=["DEMO-pagado"],
            justificacion="Todas las cuentas tienen pago registrado en la gestionadora (demo)",
        )
    cuentas = [
        CuentaDictamen(
            cuenta=_valor(r, "cuenta"),
            estado="pendiente",
            anio_ingreso=ValorConFuente(
                valor=r.valores["fecha_ingreso"][-4:],
                fuente=r.fuente.model_copy(update={"columna": "fecha_ingreso"}),
            ),
        )
        for r in pendientes
    ]
    if "FINIQUITO" in comentario:
        return Dictamen(
            tipo=TipoCaso.T4,
            motivo_verificacion="finiquito",
            reglas_aplicadas=["DEMO-finiquito"],
            justificacion="Presentó finiquito sin pago registrado (demo)",
            cuentas=cuentas,
        )
    return Dictamen(
        tipo=TipoCaso.T3,
        reglas_aplicadas=["DEMO-sin-pago"],
        justificacion=f"Está en la lista con {len(pendientes)} de {len(evidencia.registros_lista)} cuentas "
        "sin pago registrado (demo)",
        cuentas=cuentas,
    )


# Plantillas de demostración: las reales dependen de la ronda 2 (preguntas #15 y #16).
PLANTILLAS = {
    TipoCaso.T1: (
        "ejecutivo",
        "Buen día. Le comento que el cliente {{NOMBRE}}, NIT {{NIT}}, es un homónimo. Saludos.",
    ),
    TipoCaso.T2: (
        "ejecutivo",
        "Buen día. Se validó y el cliente {{NOMBRE}}, NIT {{NIT}}, ya fue eliminado de Lista Gris. Saludos.",
    ),
    # T3: el texto se elige en singular o plural según la cantidad; nunca lleva números de cuenta (h10 #13).
    TipoCaso.T3: (
        "ejecutivo",
        "Buen día. Le comento que al cliente {{NOMBRE}}, NIT {{NIT}}, le aparece registrada "
        "{{CANTIDAD}} deuda pendiente desde el {{ANIOS}}. Saludos.",
    ),
    TipoCaso.T4: (
        "area_verificacion",
        "Buen día. Solicito verificar la validez del finiquito del cliente {{NOMBRE}}, NIT {{NIT}}. Saludos.",
    ),
    TipoCaso.T5: (
        "ejecutivo",
        "Buen día. Se validó y el cliente {{NOMBRE}}, NIT {{NIT}}, ya fue eliminado de Lista Gris. Saludos.",
    ),
    TipoCaso.X: (
        "area_correspondiente",
        "Buen día. Por parte de Riesgos solo validamos Lista Gris. El cliente {{NOMBRE}}, NIT {{NIT}}, "
        "no aparece en Lista Gris, por lo que se refiere al área correspondiente. Saludos.",
    ),
    TipoCaso.T6: (
        "ejecutivo",
        "Buen día. Le comento que el finiquito del cliente {{NOMBRE}}, NIT {{NIT}}, no es válido. Saludos.",
    ),
}


def _nombre(datos: DatosSolicitud) -> ValorConFuente | None:
    partes = [
        getattr(datos, c)
        for c in ("primer_nombre", "segundo_nombre", "primer_apellido", "segundo_apellido")
        if getattr(datos, c) is not None
    ]
    if not partes:
        return None
    return ValorConFuente(valor=" ".join(p.valor for p in partes), fuente=partes[0].fuente)


def crear_redactar(ajustar: AjusteLLM | None = None):
    """Redactor de demostración con el respaldo real (verificación de cifras y plantilla pura)."""

    def redactar(
        dictamen: Dictamen | None, entrada: ResultadoReceptor, evidencia: Evidencia | None
    ) -> list[Borrador]:
        datos = entrada.datos
        if entrada.decision == "pedir_dato":
            texto = (
                "Buen día. Para continuar con la validación necesito: "
                + "; ".join(entrada.faltantes)
                + ". Saludos."
            )
            return [_borrador("pedido_dato", "ejecutivo", "demo-pedir-dato", texto, {}, None)]
        if entrada.decision == "trasladar":
            lista = entrada.lista_detectada or "otra lista"
            texto = (
                "Buen día. Por parte de Riesgos solo validamos Lista Gris; "
                f"el caso corresponde a {lista}. Saludos."
            )
            return [_borrador("correo", "area_correspondiente", "demo-traslado", texto, {}, None)]
        assert dictamen is not None
        destinatario, plantilla = PLANTILLAS[dictamen.tipo]
        campos: dict[str, ValorConFuente] = {}
        registro = evidencia.registros_lista[0] if evidencia and evidencia.registros_lista else None
        nombre = _valor(registro, "nombre") if registro else _nombre(datos)
        nit = _valor(registro, "nit") if registro else datos.nit
        if nombre:
            campos["NOMBRE"] = nombre
        if nit:
            campos["NIT"] = nit
        if dictamen.tipo is TipoCaso.T3 and dictamen.cuentas:
            plantilla = _t3_con_cantidad(plantilla, dictamen, campos)
        return [_borrador("correo", destinatario, f"demo-{dictamen.tipo.value}", plantilla, campos, ajustar)]

    return redactar


def _t3_con_cantidad(plantilla: str, dictamen: Dictamen, campos: dict[str, ValorConFuente]) -> str:
    """Cantidad de cuentas pendientes y año(s) de ingreso, con su fuente. Singular o plural lo decide el
    código, no el modelo."""
    n = len(dictamen.cuentas)
    anios = sorted({c.anio_ingreso.valor for c in dictamen.cuentas if c.anio_ingreso})
    fuente = dictamen.cuentas[0].cuenta.fuente.model_copy(update={"columna": "cuenta", "fila": None})
    campos["CANTIDAD"] = ValorConFuente(valor=str(n), fuente=fuente)
    primera = next(c.anio_ingreso for c in dictamen.cuentas if c.anio_ingreso)
    campos["ANIOS"] = ValorConFuente(valor=" y ".join(anios), fuente=primera.fuente)
    if n > 1:
        plantilla = plantilla.replace(
            "le aparece registrada {{CANTIDAD}} deuda pendiente",
            "le aparecen registradas {{CANTIDAD}} deudas pendientes",
        )
    return plantilla


def _borrador(clase, destinatario, plantilla_id, plantilla, campos, ajustar) -> Borrador:
    r = redactar_con_respaldo(plantilla, campos, ajustar)
    return Borrador(
        clase=clase,
        destinatario=destinatario,
        plantilla_id=plantilla_id,
        cuerpo=r.cuerpo,
        campos=campos,
        verificacion=r.verificacion,
        origen=r.origen,
        intentos_llm=r.intentos_llm,
        motivos_respaldo=list(r.motivos_respaldo),
    )
