"""Lectura de la captura del mensaje de denegación (D24).

La imagen SOLO sirve para clasificar la entrada (qué lista de control menciona) y transcribir el
mensaje. Nunca se toman de ella datos del cliente: en una imagen no hay verificación literal posible,
así que nombre, NIT y DPI siguen saliendo solo del correo (D2, D14).

Cascada (en ``receptor.procesar``): captura legible e identificable → texto pegado → pedir el dato.
"""

from __future__ import annotations

import base64
import hashlib
import io
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel

log = logging.getLogger(__name__)

MAX_BYTES = 5 * 1024 * 1024
LADO_MAX = 1568  # px: más grande no mejora la lectura y cuesta más tokens
FORMATOS = {"PNG", "JPEG"}
RUTA_PROMPT = Path(__file__).resolve().parents[2] / "configs" / "prompts" / "captura_sistema.md"
PROMPT_SISTEMA = RUTA_PROMPT.read_text(encoding="utf-8").strip()
NO_IDENTIFICABLE = "no identificable"


class CapturaInvalida(ValueError):
    """La captura no se puede usar (formato, tamaño o integridad)."""

    codigo = "captura_invalida"  # viaja en las respuestas de error de la API


class CapturaGrande(CapturaInvalida):
    codigo = "captura_grande"


class LecturaCaptura(BaseModel):
    """Salida estructurada de la visión. Sin «confianza»: o se puede leer o no."""

    legible: bool
    transcripcion: str
    lista_detectada: Literal["Lista Gris", "Lista Negra", "Lista de referencia", "no identificable"]

    @property
    def identificable(self) -> bool:
        return self.legible and self.lista_detectada != NO_IDENTIFICABLE


LectorCaptura = Callable[[bytes], LecturaCaptura | None]


def preparar_imagen(datos: bytes) -> bytes:
    """Valida PNG/JPG y ≤ 5 MB, y la redimensiona a lo sumo LADO_MAX px por lado (PNG)."""
    if len(datos) > MAX_BYTES:
        raise CapturaGrande(f"La captura pesa {len(datos) / 1e6:.1f} MB; el máximo es 5 MB")
    try:
        imagen = Image.open(io.BytesIO(datos))
        formato = imagen.format
        imagen.load()
    except (UnidentifiedImageError, OSError) as error:
        raise CapturaInvalida("El archivo no es una imagen válida") from error
    if formato not in FORMATOS:
        raise CapturaInvalida(f"Formato {formato} no admitido: usa PNG o JPG")
    imagen = imagen.convert("RGB")
    imagen.thumbnail((LADO_MAX, LADO_MAX))
    salida = io.BytesIO()
    imagen.save(salida, format="PNG")
    return salida.getvalue()


def sha256(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def guardar_captura(estado_dir: str | Path, caso_id: str, datos: bytes) -> tuple[str, str]:
    """Guarda la captura ya preparada en $ESTADO_DIR/capturas/<caso>/<sha256>.png."""
    huella = sha256(datos)
    ruta = Path(estado_dir) / "capturas" / caso_id / f"{huella}.png"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(datos)
    return str(ruta), huella


def cargar_captura_verificada(ruta: str | Path, huella: str | None) -> bytes:
    """Lee la captura y comprueba que no cambió desde que se guardó."""
    try:
        datos = Path(ruta).read_bytes()
    except OSError as error:
        raise CapturaInvalida("No se encontró el archivo de la captura") from error
    if huella is None or sha256(datos) != huella:
        raise CapturaInvalida("La captura cambió desde que se guardó (sha256 distinto): no se usa")
    return datos


def mensajes(datos: bytes) -> list[Any]:
    """Mensaje multimodal en el formato que entienden ChatAnthropic y ChatOpenAI (OpenRouter)."""
    from langchain_core.messages import HumanMessage, SystemMessage

    url = "data:image/png;base64," + base64.b64encode(datos).decode("ascii")
    contenido = [
        {"type": "image_url", "image_url": {"url": url}},
        {"type": "text", "text": "Lee esta captura del mensaje de denegación."},
    ]
    return [SystemMessage(PROMPT_SISTEMA), HumanMessage(content=contenido)]


def crear_lector(llm_estructurado: Any) -> LectorCaptura:
    """``llm_estructurado`` = ``con_salida_estructurada(crear_llm(), LecturaCaptura)``.

    Si el modelo falla, devuelve None y la cascada sigue con el texto pegado.
    """

    def leer(datos: bytes) -> LecturaCaptura | None:
        try:
            salida = llm_estructurado.invoke(mensajes(datos))
        except Exception as error:  # noqa: BLE001 - la cascada sigue con el texto
            log.warning("No se pudo leer la captura (%s); se usa el texto", type(error).__name__)
            return None
        lectura = salida.get("parsed") if isinstance(salida, dict) else salida
        return lectura if isinstance(lectura, LecturaCaptura) else None

    return leer
