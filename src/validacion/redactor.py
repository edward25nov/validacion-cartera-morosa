"""Redactor real: plantillas de la analista (``configs/plantillas.yaml``) llenas con datos con fuente.

- El texto es el que aprobó la analista (hoja 5 y h10 #5). El ajuste con LLM (D15) queda **apagado por
  defecto** con agentes reales (D28): no se reescribe un texto aprobado. Sigue disponible con ``ajustar``.
- Los datos del cliente van como marcadores con su fuente y el verificador revisa toda cifra (D2). Los datos
  fijos (gestionadora, contacto, área de traslado) son texto de la plantilla.
- **Confidencialidad (h10 #13):** ningún borrador lleva números de cuenta. Además de que las plantillas no
  los tienen, se comparan todas las secuencias de dígitos del texto, normalizadas como cuentas (sin ceros a
  la izquierda ni separadores, D20), contra las cuentas de la evidencia; si alguna aparece, se descarta el
  texto y se usa la plantilla pura.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from validacion.esquemas import (
    Borrador,
    Dictamen,
    Evidencia,
    Fuente,
    ResultadoReceptor,
    TipoCaso,
    ValorConFuente,
)
from validacion.fuentes import normalizar_cuenta
from validacion.redaccion import AjusteLLM, redactar_con_respaldo

RUTA_PLANTILLAS = Path(__file__).resolve().parents[2] / "configs" / "plantillas.yaml"
GUATEMALA = ZoneInfo("America/Guatemala")
MESES = ("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre").split()
_DIGITOS = re.compile(r"\d[\d\s.\-]*\d|\d")

Redactar = Callable[[Dictamen | None, ResultadoReceptor, Evidencia | None], list[Borrador]]

DATOS_FALTANTES = {
    "primer_nombre": "el primer nombre",
    "segundo_nombre": "el segundo nombre",
    "primer_apellido": "el primer apellido",
    "segundo_apellido": "el segundo apellido",
    "nit": "el NIT",
    "dpi": "el DPI",
    "fecha_nacimiento": "la fecha de nacimiento",
}


def saludo(ahora: datetime | None = None) -> str:
    hora = (ahora or datetime.now(GUATEMALA)).astimezone(GUATEMALA).hour
    return "Buen día" if hora < 12 else "Buena tarde"


def enumerar(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]


def dato_faltante_de(faltantes: list[str]) -> str:
    """Faltantes del Receptor («nit (digito_verificador)», «captura del mensaje…») en palabras."""
    partes = []
    for f in faltantes:
        campo, _, motivo = f.partition(" (")
        texto = DATOS_FALTANTES.get(campo)
        if texto is None:
            partes.append(f if f.startswith(("la ", "el ")) else f"la {f}")
        else:
            partes.append(f"{texto} correcto" if motivo and campo in ("nit", "dpi") else texto)
    return enumerar(partes) if partes else "los datos del cliente"


def cuentas_en(texto: str, evidencia: Evidencia | None) -> list[str]:
    """Cuentas de la evidencia que aparecen en el texto, comparadas sin ceros ni separadores."""
    if evidencia is None:
        return []
    filas = [
        *evidencia.registros_lista,
        *(c.registro for c in evidencia.coincidencias_nombre),
        *evidencia.pagos,
    ]
    cuentas = {normalizar_cuenta(r.valores.get("cuenta")) for r in filas} - {None}
    vistas = {normalizar_cuenta(m.group()) for m in _DIGITOS.finditer(texto)}
    # También cada grupo suelto, por si la cuenta va partida en bloques dentro de una cifra más larga.
    vistas |= {
        normalizar_cuenta(g) for m in _DIGITOS.finditer(texto) for g in re.split(r"[\s.\-]", m.group())
    }
    return sorted(cuentas & vistas)


def crear_redactar(
    ajustar: AjusteLLM | None = None,
    ruta: Path = RUTA_PLANTILLAS,
    reloj: Callable[[], datetime] | None = None,
) -> Redactar:
    config = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    plantillas: dict[str, dict[str, Any]] = config["plantillas"]
    fijos: dict[str, str] = config["datos_fijos"]
    cierre: str = config["cierre"]

    def texto_base(clave: str, extra: dict[str, str]) -> str:
        p = plantillas[clave]
        cuerpo = p["cuerpo"].rstrip("\n")
        if clave != "pedido_datos":  # h10 #5 ya trae su despedida
            cuerpo += "\n" + cierre.rstrip("\n")
        if p.get("asunto"):
            cuerpo = f"Asunto: {p['asunto']}\n\n{cuerpo}"
        for marcador, valor in {"SALUDO": saludo(reloj() if reloj else None), **fijos, **extra}.items():
            cuerpo = cuerpo.replace(f"{{{{{marcador}}}}}", valor)
        return cuerpo

    def borrador(clave: str, plantilla: str, campos: dict[str, ValorConFuente], evidencia, clase="correo"):
        r = redactar_con_respaldo(plantilla, campos, ajustar)
        motivos = list(r.motivos_respaldo)
        cuerpo, verificacion, origen, intentos = r.cuerpo, r.verificacion, r.origen, r.intentos_llm
        filtradas = cuentas_en(cuerpo, evidencia)
        if filtradas:  # defensa en profundidad: nunca sale un número de cuenta
            pura = redactar_con_respaldo(plantilla, campos, None)
            cuerpo, verificacion, origen = pura.cuerpo, pura.verificacion, "plantilla_pura"
            motivos.append(f"número de cuenta en el texto ({len(filtradas)}): se usó la plantilla pura")
        return Borrador(
            clase=clase,
            destinatario=plantillas[clave]["destinatario"],
            plantilla_id=clave,
            cuerpo=cuerpo,
            campos=campos,
            verificacion=verificacion,
            origen=origen,
            intentos_llm=intentos,
            motivos_respaldo=motivos,
        )

    def ficha(datos, evidencia: Evidencia | None) -> tuple[str, dict[str, ValorConFuente]]:
        """NOMBRE, DPI, NIT y FECHA DE NACIMIENTO con lo que envió el ejecutivo; DPI y fecha de la SAT si no
        vinieron (h10 #15: «si se logra obtener más detalle, se agrega»). Las líneas sin dato se omiten."""
        campos: dict[str, ValorConFuente] = {}
        partes = [
            getattr(datos, c)
            for c in ("primer_nombre", "segundo_nombre", "primer_apellido", "segundo_apellido")
            if getattr(datos, c)
        ]
        if partes:
            campos["NOMBRE"] = ValorConFuente(
                valor=" ".join(p.valor for p in partes).upper(), fuente=partes[0].fuente
            )
        sat = evidencia.sat if evidencia else None
        for marcador, campo in (("DPI", "dpi"), ("NIT", "nit"), ("FECHA_NACIMIENTO", "fecha_nacimiento")):
            valor = getattr(datos, campo)
            if valor is None and sat is not None and sat.valores.get(campo) and campo != "nit":
                valor = ValorConFuente(
                    valor=sat.valores[campo], fuente=sat.fuente.model_copy(update={"columna": campo})
                )
            if valor is not None:
                campos[marcador] = valor
        etiquetas = (
            ("NOMBRE", "NOMBRE"),
            ("DPI", "DPI"),
            ("NIT", "NIT"),
            ("FECHA_NACIMIENTO", "FECHA DE NACIMIENTO"),
        )
        lineas = [f"{etiqueta}: {{{{{m}}}}}" for m, etiqueta in etiquetas if m in campos]
        return "\n".join(lineas), campos

    def redactar(
        dictamen: Dictamen | None, entrada: ResultadoReceptor, evidencia: Evidencia | None
    ) -> list[Borrador]:
        datos = entrada.datos
        if entrada.decision == "pedir_dato":
            texto = texto_base("pedido_datos", {"DATO_FALTANTE": dato_faltante_de(entrada.faltantes)})
            return [borrador("pedido_datos", texto, {}, evidencia, clase="pedido_dato")]
        if entrada.decision == "trasladar":
            lista = entrada.lista_detectada or "otra lista"
            campos = {}
            if entrada.denegacion is not None:  # la lista sale de la captura o del texto de la denegación
                campos["LISTA"] = ValorConFuente(valor=lista, fuente=entrada.denegacion.fuente)
                texto = texto_base("X_otra_lista", {})
            else:
                texto = texto_base("X_otra_lista", {"LISTA": lista})
            return [borrador("X_otra_lista", texto, campos, evidencia)]
        if dictamen is None or dictamen.tipo is TipoCaso.E:
            return []
        if dictamen.tipo is TipoCaso.P:
            texto = texto_base(
                "pedido_datos", {"DATO_FALTANTE": dictamen.dato_faltante or "los datos del cliente"}
            )
            return [borrador("pedido_datos", texto, {}, evidencia, clase="pedido_dato")]
        if dictamen.tipo is TipoCaso.X:
            return [borrador("X_no_aparece", texto_base("X_no_aparece", {}), {}, evidencia)]
        clave = dictamen.tipo.value
        if dictamen.tipo is TipoCaso.T4:
            clave = f"T4_{dictamen.motivo_verificacion or 'finiquito'}"
        bloque, campos = ficha(datos, evidencia)
        extra = {"FICHA": bloque}
        if dictamen.tipo is TipoCaso.T3:
            n = len(dictamen.cuentas)
            anios = sorted({c.anio_ingreso.valor for c in dictamen.cuentas if c.anio_ingreso})
            fuente = dictamen.cuentas[0].cuenta.fuente.model_copy(update={"columna": "cuenta", "fila": None})
            campos["CANTIDAD"] = ValorConFuente(valor=str(n), fuente=fuente)
            primera = next((c.anio_ingreso for c in dictamen.cuentas if c.anio_ingreso), None)
            if primera is not None:
                campos["ANIOS"] = ValorConFuente(valor=" y ".join(anios), fuente=primera.fuente)
            extra["DEUDAS"] = (
                "aparece registrada {{CANTIDAD}} deuda pendiente"
                if n == 1
                else "aparecen registradas {{CANTIDAD}} deudas pendientes"
            )
        if clave == "T4_finiquito" and evidencia is not None and evidencia.finiquito is not None:
            fin = evidencia.finiquito
            formulario = Fuente(origen="formulario", columna="finiquito")
            campos["MES_EMISION"] = ValorConFuente(
                valor=MESES[fin.fecha_emision.month - 1], fuente=formulario
            )
            campos["ANIO_EMISION"] = ValorConFuente(valor=str(fin.fecha_emision.year), fuente=formulario)
            campos["ANIO_CANCELACION"] = ValorConFuente(
                valor=str(fin.fecha_cancelacion.year), fuente=formulario
            )
        return [borrador(clave, texto_base(clave, extra), campos, evidencia)]

    return redactar
