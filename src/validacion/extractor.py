"""Agente 1 · Receptor: la parte con LLM (D14).

Claude solo PROPONE: la clasificación de la solicitud y los valores de identidad copiados del
correo. Nada de esto se usa sin pasar por ``receptor.procesar`` (verificación literal contra el
correo, formato, completitud) y por la confirmación de la analista (interrupción #0).

Si el modelo falla (tiempo agotado, error de la API, salida que no se puede leer, negativa), el
Receptor no se detiene: devuelve una extracción vacía y la analista completa el formulario a mano.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from validacion.esquemas import Solicitud
from validacion.receptor import Extraccion, Extractor
from validacion.verificacion_entrada import CAMPOS

log = logging.getLogger(__name__)

RUTA_PROMPT = Path(__file__).resolve().parents[2] / "configs" / "prompts" / "receptor_sistema.md"
PROMPT_SISTEMA = RUTA_PROMPT.read_text(encoding="utf-8").strip()

PLANTILLA_USUARIO = """Correo del ejecutivo:
<<<
{correo}
>>>

Mensaje de denegación del sistema (si lo adjuntaron):
<<<
{mensaje}
>>>"""


class ExtraccionLLM(BaseModel):
    """Esquema de salida estructurada que se le pide al modelo."""

    clasificacion: Literal["lista_gris", "otra_lista", "fuera_de_tarea"]
    lista_detectada: str | None = Field(None, description="Nombre de la otra lista, si aplica")
    motivo: str = Field(description="Una oración: por qué esta clasificación")
    primer_nombre: str | None = None
    segundo_nombre: str | None = None
    primer_apellido: str | None = None
    segundo_apellido: str | None = None
    apellido_casada: str | None = None
    nit: str | None = None
    dpi: str | None = None
    fecha_nacimiento: str | None = Field(None, description="Tal como aparece en el correo")

    def a_extraccion(self) -> Extraccion:
        valores = {c: getattr(self, c) for c in CAMPOS}
        return Extraccion(
            clasificacion=self.clasificacion,
            lista_detectada=self.lista_detectada,
            motivo=self.motivo,
            valores=valores,
        )


def mensajes(solicitud: Solicitud) -> list[tuple[str, str]]:
    usuario = PLANTILLA_USUARIO.format(
        correo=solicitud.correo_original.strip(),
        mensaje=(solicitud.mensaje_denegacion or "(no adjuntaron)").strip(),
    )
    return [("system", PROMPT_SISTEMA), ("human", usuario)]


EXTRACCION_VACIA_MOTIVO = "El modelo no respondió; completa los datos en el formulario"


def crear_extractor(llm_estructurado: Any) -> Extractor:
    """``llm_estructurado`` = ``con_salida_estructurada(crear_llm(), ExtraccionLLM)`` (include_raw=True)."""

    def extraer(solicitud: Solicitud) -> Extraccion:
        try:
            salida = llm_estructurado.invoke(mensajes(solicitud))
        except Exception as error:  # noqa: BLE001 - cualquier falla del modelo cae al formulario manual
            log.warning("El extractor falló (%s); se pasa a captura manual", type(error).__name__)
            return Extraccion(clasificacion="lista_gris", motivo=EXTRACCION_VACIA_MOTIVO, fallida=True)
        propuesta = salida.get("parsed") if isinstance(salida, dict) else salida
        if not isinstance(propuesta, ExtraccionLLM):
            log.warning("El extractor no devolvió una salida legible; se pasa a captura manual")
            return Extraccion(clasificacion="lista_gris", motivo=EXTRACCION_VACIA_MOTIVO, fallida=True)
        return propuesta.a_extraccion()

    return extraer
