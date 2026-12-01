"""Modelos de petición y respuesta de la API (D26).

Las cargas útiles de las interrupciones ya son JSON (el grafo las arma con ``_json``): la API las
devuelve tal cual dentro de ``Interrupcion.carga``, así la interfaz y la API ven lo mismo.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PANTALLA = {"confirmar_entrada": "#0", "revision": "#1", "verificacion_finiquito": "#2"}

EstadoCaso = Literal["abierto", "terminado"]


class Salud(BaseModel):
    estado: Literal["ok"] = "ok"


class ComponenteLLM(BaseModel):
    proveedor: str
    modelo: str
    con_clave: bool = Field(description="False: sin clave del modelo, la analista captura los datos a mano")


class SaludDetalle(BaseModel):
    estado: Literal["ok", "degradado"]
    version: str
    agentes: Literal["demo", "real"]
    checkpointer: Literal["ok", "error"]
    mlflow: Literal["ok", "inalcanzable", "apagada"]
    llm: ComponenteLLM
    clave_api_de_ejemplo: bool = Field(description="True: la API usa la clave de .env.example; cámbiala")


class Interrupcion(BaseModel):
    id: str = Field(description="Cambia en cada reenvío: se manda de vuelta en /reanudar")
    tipo: Literal["confirmar_entrada", "revision", "verificacion_finiquito"]
    pantalla: Literal["#0", "#1", "#2"]
    carga: dict[str, Any] = Field(
        description="Lo que la analista ve; trae «error» si su respuesta no se aplicó"
    )


class PasoRespuesta(BaseModel):
    caso_id: str
    estado: EstadoCaso
    interrupcion: Interrupcion | None
    latencia_seg: float
    trace_id: str | None = Field(description="Traza del tramo en MLflow (None si la bitácora está apagada)")
    run_registrado: bool | None = Field(description="Solo al terminar: si se registró el run del caso")


class ResumenCaso(BaseModel):
    caso_id: str
    estado: EstadoCaso
    esperando: str | None = Field(description="Pantalla pendiente (#0, #1 o #2) si el caso sigue abierto")
    tipo_espera: Literal["confirmar_entrada", "revision", "verificacion_finiquito"] | None = Field(
        None, description="Tipo de la interrupción pendiente"
    )
    tipo_final: str | None = Field(description="Tipo de dictamen final si el caso terminó")


class DetalleCaso(BaseModel):
    caso_id: str
    estado: EstadoCaso
    interrupcion: Interrupcion | None
    tiene_captura: bool
    valores: dict[str, Any] = Field(
        description="Estado: entrada, evidencia, dictámenes, borradores, revisiones, eventos y tiempos"
    )


class Reanudacion(BaseModel):
    """Respuesta de la analista a la pantalla pendiente.

    Un sobre mal formado (falta un campo, tipos) es 422. Una respuesta bien formada pero que el caso
    no acepta (p. ej. una decisión desconocida) es 200: la misma pantalla regresa con ``error``.
    """

    model_config = ConfigDict(extra="forbid")

    interrupcion_id: str = Field(description="El id de la interrupción que se está respondiendo")
    respuesta: dict[str, Any] | str = Field(
        description="#0: ConfirmacionEntrada · #1: revisión · #2: «valido» o «fraudulento»"
    )
    segundos_pantalla: float = Field(0.0, ge=0, le=86_400, description="Tiempo de la analista en la pantalla")


class RegistroRun(BaseModel):
    creado: bool = Field(description="False si el run ya existía")


class ErrorApi(BaseModel):
    detail: str
    codigo: str = Field(description="Código estable del error (p. ej. pantalla_vieja, caso_existente)")
