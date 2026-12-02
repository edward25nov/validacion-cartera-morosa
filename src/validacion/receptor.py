"""Agente 1 · Receptor: parte determinista.

El modelo (inyectado como ``Extractor``) solo propone una clasificación y unos valores; aquí:

1. los valores pasan por la verificación literal contra el correo (``verificacion_entrada``);
2. se revisa la completitud y el formato (NIT con ``nit.py``, fecha);
3. se decide la ruta: ``valida``, ``pedir_dato``, ``trasladar`` o ``fuera_de_tarea``.

Después la analista confirma o corrige los datos en el formulario (interrupción #0); lo que
cambia pasa a tener origen «formulario» y queda registrado con su valor anterior.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import Field

from validacion.esquemas import DatosSolicitud, Fuente, Modelo, ResultadoReceptor, Solicitud, ValorConFuente
from validacion.nit import validar_nit
from validacion.verificacion_entrada import CAMPOS, CAMPOS_FECHA, parsear_fecha, verificar_extraccion

if TYPE_CHECKING:
    from validacion.vision import LecturaCaptura

# Hoja 3 del levantamiento: «Primero reviso que tenga toda la información (mínimo nombre y NIT)».
# Si DPI y fecha de nacimiento también son obligatorios lo dice la pregunta #4 de la ronda 2.
REQUERIDOS = ("primer_nombre", "primer_apellido", "nit")
# Hoja 3: el mensaje de denegación dice si el caso es de Lista Gris o se traslada. Sin captura legible
# ni texto, se le pide al ejecutivo (D24).
FALTANTE_DENEGACION = "captura del mensaje de denegación"
DIGITOS_DPI = 13

Clasificacion = Literal["lista_gris", "otra_lista", "fuera_de_tarea"]
Decision = Literal["valida", "pedir_dato", "trasladar", "fuera_de_tarea"]


class Extraccion(Modelo):
    """Lo que propone el modelo (salida estructurada). Nada de esto se usa sin verificar."""

    clasificacion: Clasificacion
    lista_detectada: str | None = None
    motivo: str = ""
    valores: dict[str, str | None] = Field(default_factory=dict)
    fallida: bool = False  # el modelo no respondió o no se pudo leer su salida


Extractor = Callable[[Solicitud], Extraccion]


class ConfirmacionEntrada(Modelo):
    """Respuesta de la analista en la interrupción #0.

    ``valores``: valor final por campo (``None`` lo borra); los campos que no vienen no cambian.
    ``decision``: solo si la analista corrige la clasificación del Receptor.
    """

    valores: dict[str, str | None] = Field(default_factory=dict)
    decision: Decision | None = None
    comentario: str | None = None  # obligatorio si fuerza «pedir_dato» sin datos faltantes
    denegacion: str | None = None  # transcripción corregida o pegada (None: sin cambio; "": se borra)


class Cambio(Modelo):
    campo: str
    antes: str | None
    despues: str | None


def evaluar(
    datos: DatosSolicitud,
    *,
    decision_forzada: Decision | None = None,
    descartados: list[str] | None = None,
    lista_detectada: str | None = None,
    motivo: str = "",
    extraccion_fallida: bool = False,
    denegacion: ValorConFuente | None = None,
    aviso_captura: str | None = None,
) -> ResultadoReceptor:
    """Completitud y formato → decisión. ``trasladar`` y ``fuera_de_tarea`` no dependen de los datos."""
    faltantes = [c for c in REQUERIDOS if getattr(datos, c) is None]
    if denegacion is None:
        faltantes.append(FALTANTE_DENEGACION)

    nit_valido = nit_motivo = None
    if datos.nit is not None:
        r = validar_nit(datos.nit.valor)
        nit_valido, nit_motivo = r.valido, (r.motivo.value if r.motivo else None)
        if not r.valido:
            # h10 #10: todos los NIT traen «-» y no aparecen CUI de 13 dígitos; un NIT inválido se pide.
            faltantes.append(f"nit ({nit_motivo})")

    # El DPI (CUI) tiene 13 dígitos. Uno incompleto es un dato incorrecto y se pide (h10 #5).
    if datos.dpi is not None and len([c for c in datos.dpi.valor if c.isdigit()]) != DIGITOS_DPI:
        faltantes.append("dpi (formato inválido)")

    for campo in CAMPOS_FECHA:
        valor = getattr(datos, campo)
        if valor is not None and parsear_fecha(valor.valor) is None:
            faltantes.append(f"{campo} (formato inválido)")

    # Trasladar, fuera de la tarea o pedir un dato se respetan si vienen forzados (por la
    # clasificación o por la analista). «valida» nunca se fuerza: con faltantes se pide el dato.
    if decision_forzada in ("trasladar", "fuera_de_tarea", "pedir_dato"):
        decision: Decision = decision_forzada
    else:
        decision = "pedir_dato" if faltantes else "valida"

    return ResultadoReceptor(
        decision=decision,
        datos=datos,
        faltantes=faltantes,
        descartados=descartados or [],
        nit_valido=nit_valido,
        nit_motivo=nit_motivo,
        lista_detectada=lista_detectada,
        motivo=motivo,
        extraccion_fallida=extraccion_fallida,
        denegacion=denegacion,
        aviso_captura=aviso_captura,
    )


def resolver_denegacion(
    solicitud: Solicitud, lectura: LecturaCaptura | None, aviso: str | None = None
) -> tuple[ValorConFuente | None, str | None, str | None]:
    """Cascada de la D24: captura legible e identificable → texto pegado → nada (se pide).

    Devuelve el mensaje con su fuente, la lista que detectó la captura (si la usó) y el aviso.
    """
    if lectura is not None and lectura.identificable:
        archivo = Path(solicitud.captura_ruta).name if solicitud.captura_ruta else None
        valor = ValorConFuente(valor=lectura.transcripcion, fuente=Fuente(origen="captura", archivo=archivo))
        return valor, lectura.lista_detectada, aviso
    if solicitud.captura_ruta and aviso is None:
        aviso = "La captura no se pudo leer o no identifica la lista"
    texto = (solicitud.mensaje_denegacion or "").strip()
    if texto:
        valor = ValorConFuente(valor=texto, fuente=Fuente(origen="texto_denegacion"))
        return valor, None, f"{aviso}: se usa el texto pegado" if aviso else None
    return None, None, f"{aviso} y no hay texto pegado: hay que pedir la captura" if aviso else None


def procesar(
    solicitud: Solicitud, extraer: Extractor, lectura: LecturaCaptura | None = None, aviso: str | None = None
) -> ResultadoReceptor:
    denegacion, lista_captura, aviso = resolver_denegacion(solicitud, lectura, aviso)
    # El modelo de texto ve el mensaje elegido por la cascada (transcripción o texto pegado).
    propuesta = extraer(
        solicitud.model_copy(update={"mensaje_denegacion": denegacion.valor if denegacion else None})
    )
    datos, descartados = verificar_extraccion(solicitud.correo_original, propuesta.valores)
    clasificacion, lista = propuesta.clasificacion, propuesta.lista_detectada
    if lista_captura is not None and clasificacion != "fuera_de_tarea":
        # Primero la captura: si identifica la lista, manda sobre lo que infirió el modelo de texto.
        clasificacion = "lista_gris" if lista_captura == "Lista Gris" else "otra_lista"
        lista = None if clasificacion == "lista_gris" else lista_captura
    forzada: Decision | None = {"otra_lista": "trasladar", "fuera_de_tarea": "fuera_de_tarea"}.get(
        clasificacion
    )
    return evaluar(
        datos,
        decision_forzada=forzada,
        descartados=descartados,
        lista_detectada=lista,
        motivo=propuesta.motivo,
        extraccion_fallida=propuesta.fallida,
        denegacion=denegacion,
        aviso_captura=aviso,
    )


def aplicar_confirmacion(
    entrada: ResultadoReceptor, confirmacion: ConfirmacionEntrada
) -> tuple[ResultadoReceptor, list[Cambio]]:
    """Aplica las correcciones de la analista y vuelve a evaluar la entrada."""
    campos = {c: getattr(entrada.datos, c) for c in CAMPOS}
    cambios: list[Cambio] = []
    for campo, nuevo in confirmacion.valores.items():
        if campo not in CAMPOS:
            raise ValueError(f"Campo desconocido en la confirmación: {campo}")
        actual = campos[campo]
        nuevo = nuevo.strip() if isinstance(nuevo, str) and nuevo.strip() else None
        antes = actual.valor if actual else None
        if nuevo == antes:
            continue
        campos[campo] = ValorConFuente(valor=nuevo, fuente=Fuente(origen="formulario")) if nuevo else None
        cambios.append(Cambio(campo=campo, antes=antes, despues=nuevo))

    denegacion = entrada.denegacion
    if confirmacion.denegacion is not None:
        nuevo = confirmacion.denegacion.strip() or None
        antes = denegacion.valor if denegacion else None
        if nuevo != antes:
            denegacion = ValorConFuente(valor=nuevo, fuente=Fuente(origen="formulario")) if nuevo else None
            cambios.append(Cambio(campo="mensaje_denegacion", antes=antes, despues=nuevo))

    forzada = confirmacion.decision
    if forzada is None and entrada.decision in ("trasladar", "fuera_de_tarea"):
        forzada = entrada.decision
    nueva = evaluar(
        DatosSolicitud(**campos),
        decision_forzada=forzada,
        descartados=entrada.descartados,
        lista_detectada=entrada.lista_detectada,
        motivo=entrada.motivo,
        extraccion_fallida=entrada.extraccion_fallida,
        denegacion=denegacion,
        aviso_captura=entrada.aviso_captura,
    )
    if confirmacion.decision == "pedir_dato" and not nueva.faltantes:
        # Sin faltantes, el pedido de datos saldría vacío: la analista debe decir qué pide.
        comentario = (confirmacion.comentario or "").strip()
        if not comentario:
            raise ValueError("Para pedir un dato sin campos faltantes, indica en el comentario qué se pide")
        nueva = nueva.model_copy(update={"faltantes": [f"solicitado por la analista: {comentario}"]})
    return nueva, cambios
