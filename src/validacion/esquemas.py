"""Modelos de datos del flujo y estado del grafo.

Principio: todo dato que llega a un borrador lleva su procedencia (``Fuente``). Los campos que
dependen de las respuestas de la analista a la ronda 2 están marcados con ``pendiente ronda 2 #N``
(número de pregunta de la hoja 10 del levantamiento).
"""

from __future__ import annotations

import operator
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Modelo(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------- procedencia


class Fuente(Modelo):
    """De dónde salió un valor.

    ``correo`` y ``formulario`` son las dos formas posibles de capturar la solicitud (decisión
    pendiente de Edward, D14); ``analista`` marca lo que ella corrige en la revisión.
    """

    origen: Literal[
        "correo", "formulario", "lista", "gestionadora", "sat", "analista", "captura", "texto_denegacion"
    ]
    archivo: str | None = None
    hoja: str | None = None
    fila: int | None = None
    columna: str | None = None
    posicion: tuple[int, int] | None = None  # inicio y fin en el texto del correo


class ValorConFuente(Modelo):
    valor: str
    fuente: Fuente


# ---------------------------------------------------------------- entrada


class TipoCaso(StrEnum):
    T1 = "T1"  # Homónimo
    T2 = "T2"  # Pago registrado
    T3 = "T3"  # Sin pago registrado
    T4 = "T4"  # Recepción de finiquito
    T5 = "T5"  # Finiquito válido
    T6 = "T6"  # Finiquito fraudulento
    E = "E"  # Escalamiento
    X = "X"  # Fuera de la tarea / otra lista
    # Pedido de datos que decide el Dictaminador después de investigar (h3 r9: «se escala a la analista o
    # se pide el dato»; supuesto C, D27). No es un tipo de dictamen T1–T6: se reporta con el pedir_dato del
    # Receptor como «pedido de datos». La analista puede reclasificar DESDE P, no HACIA P.
    P = "P"


MotivoVerificacion = Literal["finiquito", "fraude"]
RESULTADOS_VERIFICACION: dict[str, tuple[str, str]] = {
    "finiquito": ("valido", "fraudulento"),  # h3 r5–r6
    "fraude": ("cancelada", "pendiente"),  # supuesto A (h10 #6): verificación de la cuenta con el área
}


class Finiquito(Modelo):
    fecha_emision: date
    fecha_cancelacion: date


class Solicitud(Modelo):
    """Lo que la analista ingresa al sistema, tal cual."""

    correo_original: str = ""
    mensaje_denegacion: str | None = None  # texto pegado o transcrito; pendiente ronda 2 #17 y #18
    finiquito: Finiquito | None = None
    # La captura NO va en el estado (lo inflaría): se guarda en $ESTADO_DIR/capturas/ y aquí va su
    # ruta y su sha256, que se verifica al leerla (D24).
    captura_ruta: str | None = None
    captura_sha256: str | None = None


class DatosSolicitud(Modelo):
    """Datos de identidad ya verificados contra su origen (correo o formulario)."""

    primer_nombre: ValorConFuente | None = None
    segundo_nombre: ValorConFuente | None = None
    primer_apellido: ValorConFuente | None = None
    segundo_apellido: ValorConFuente | None = None
    apellido_casada: ValorConFuente | None = None  # pendiente ronda 2 #3
    nit: ValorConFuente | None = None
    dpi: ValorConFuente | None = None  # pendiente ronda 2 #4
    fecha_nacimiento: ValorConFuente | None = None  # pendiente ronda 2 #4


class ResultadoReceptor(Modelo):
    decision: Literal["valida", "pedir_dato", "trasladar", "fuera_de_tarea"]
    datos: DatosSolicitud = Field(default_factory=DatosSolicitud)
    faltantes: list[str] = Field(default_factory=list)
    descartados: list[str] = Field(default_factory=list)  # valores propuestos que no aparecen en el origen
    nit_valido: bool | None = None
    nit_motivo: str | None = None
    lista_detectada: str | None = None
    motivo: str = ""
    extraccion_fallida: bool = False  # el modelo no respondió: la analista captura a mano
    denegacion: ValorConFuente | None = None  # mensaje de denegación: de la captura o del texto pegado
    aviso_captura: str | None = None  # por qué no se usó la captura, si la había


# ---------------------------------------------------------------- evidencia


class Registro(Modelo):
    """Una fila de una fuente (lista, gestionadora o padrón SAT simulado)."""

    valores: dict[str, str]
    fuente: Fuente


class Coincidencia(Modelo):
    registro: Registro
    nivel: str  # exacta | parcial | orden_distinto | distinta (nombres.py, h4 y h10 #2)
    detalle: str = ""


class ComentarioLeido(Modelo):
    texto: str
    tipo: str  # pagado | presento_finiquito | fallecido | otro_nit | otro (h10 #8)
    fuente: Fuente


class Evidencia(Modelo):
    registros_lista: list[Registro] = Field(default_factory=list)
    pagos: list[Registro] = Field(default_factory=list)
    coincidencias_nombre: list[Coincidencia] = Field(default_factory=list)
    sat: Registro | None = None
    comentarios: list[ComentarioLeido] = Field(default_factory=list)
    # Dato estructurado de la solicitud (no el correo): lo agrega el nodo del Investigador para la regla T4.
    finiquito: Finiquito | None = None
    advertencias: list[str] = Field(default_factory=list)  # controles que no deciden (h10 #14)


# ---------------------------------------------------------------- dictamen


class CuentaDictamen(Modelo):
    cuenta: ValorConFuente
    estado: str  # pendiente ronda 2 #6 y #13
    anio_ingreso: ValorConFuente | None = None


class ResumenEscalamiento(Modelo):
    """Por qué se escala, armado por el Dictaminador sin LLM."""

    motivo: str
    reglas: list[str]
    evidencia: list[ValorConFuente] = Field(default_factory=list)


REGLA_OVERRIDE = "override_analista"


class Dictamen(Modelo):
    tipo: TipoCaso
    reglas_aplicadas: list[str]
    justificacion: str
    cuentas: list[CuentaDictamen] = Field(default_factory=list)
    resumen_escalamiento: ResumenEscalamiento | None = None
    # T4 = el caso espera una verificación: del finiquito presentado o de la cuenta con estatus Fraude.
    motivo_verificacion: MotivoVerificacion | None = None
    dato_faltante: str | None = None  # P: qué se le pide al ejecutivo
    supuestos: list[str] = Field(default_factory=list)  # letras de los supuestos del equipo aplicados (D27)

    @model_validator(mode="after")
    def _escalamiento_con_resumen(self) -> Dictamen:
        if self.tipo is TipoCaso.E and self.resumen_escalamiento is None:
            raise ValueError("Un dictamen E necesita resumen_escalamiento")
        if (self.tipo is TipoCaso.T4) != (self.motivo_verificacion is not None):
            raise ValueError("motivo_verificacion va si y solo si el dictamen es T4")
        if (self.tipo is TipoCaso.P) != bool(self.dato_faltante):
            raise ValueError("dato_faltante va si y solo si el dictamen es P")
        return self


# ---------------------------------------------------------------- borradores y revisión


class VerificacionDatos(Modelo):
    ok: bool
    no_encontrados: list[str] = Field(default_factory=list)


class Borrador(Modelo):
    clase: Literal["correo", "ficha", "pedido_dato"]
    destinatario: str
    plantilla_id: str
    cuerpo: str
    campos: dict[str, ValorConFuente] = Field(default_factory=dict)
    verificacion: VerificacionDatos
    origen: Literal["llm", "plantilla_pura"]
    intentos_llm: int = 0
    motivos_respaldo: list[str] = Field(default_factory=list)  # por qué se descartó el ajuste del modelo
    ronda: int = 0  # la asigna el grafo: cada paso por el Redactor es una ronda nueva


class Revision(Modelo):
    decision: Literal["aprobado", "corregido", "descartado", "reclasificado"]
    tipo_corregido: TipoCaso | None = None
    textos_finales: dict[int, str] = Field(default_factory=dict)  # índice del borrador → texto aprobado
    editados: list[int] = Field(default_factory=list)  # lo calcula el grafo: borradores cuyo texto cambió
    ronda_borradores: int | None = None  # lo fija el grafo: ronda de borradores revisada
    minutos_revision: float | None = None
    comentario: str | None = None

    @property
    def editado(self) -> bool:
        return bool(self.editados)

    @model_validator(mode="after")
    def _reclasificar_con_tipo(self) -> Revision:
        if (self.decision == "reclasificado") != (self.tipo_corregido is not None):
            raise ValueError("tipo_corregido va si y solo si la decisión es «reclasificado»")
        if self.tipo_corregido is TipoCaso.P:
            raise ValueError(
                "No se reclasifica hacia P: para pedir un dato está la decisión de la entrada (#0)"
            )
        return self


class TiempoAnalista(Modelo):
    """Tiempo de pantalla de la analista en una interrupción, medido por la UI.

    Incluye los reenvíos por respuestas inválidas: es tiempo que la analista dedicó al caso.
    """

    interrupcion: Literal["ingreso", "confirmar_entrada", "revision", "verificacion"]
    segundos: float = Field(ge=0)
    hora: datetime


class Evento(Modelo):
    nodo: str
    hora: datetime
    resumen: str


# ---------------------------------------------------------------- estado del grafo


class EstadoCaso(TypedDict, total=False):
    caso_id: str
    contexto: dict[str, str]  # modo, operador, agentes, modelo, proveedor y versión, fijados al iniciar
    solicitud: Solicitud
    entrada: ResultadoReceptor
    evidencia: Evidencia
    verificacion_finiquito: Literal["valido", "fraudulento", "cancelada", "pendiente"] | None
    dictamenes: Annotated[list[Dictamen], operator.add]  # historial: el vigente es el último
    borradores: Annotated[list[Borrador], operator.add]  # historial: las vigentes son las de la última ronda
    revisiones: Annotated[list[Revision], operator.add]  # historial: la vigente es la última
    eventos: Annotated[list[Evento], operator.add]
    tiempos: Annotated[list[TiempoAnalista], operator.add]  # tiempo de la analista en las interrupciones


def dictamen_vigente(estado: EstadoCaso) -> Dictamen | None:
    dictamenes = estado.get("dictamenes") or []
    return dictamenes[-1] if dictamenes else None


def revision_vigente(estado: EstadoCaso) -> Revision | None:
    revisiones = estado.get("revisiones") or []
    return revisiones[-1] if revisiones else None


def ultima_ronda(estado: EstadoCaso) -> int:
    return max((b.ronda for b in estado.get("borradores") or []), default=0)
