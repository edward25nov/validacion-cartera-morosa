"""Comparación de una extracción del Receptor con la respuesta esperada (pruebas y evaluación).

Se usa igual con el modelo real (marcador ``llm``) y con las salidas congeladas (sin red).
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from typing import Any

from validacion.esquemas import Solicitud
from validacion.nit import mismo_nit
from validacion.receptor import Extraccion, procesar

RAIZ = Path(__file__).resolve().parents[2]
CORREOS = RAIZ / "tests" / "fixtures" / "correos_receptor.json"
CONGELADAS = RAIZ / "tests" / "fixtures" / "extracciones_congeladas.json"
# Conjunto retenido: nunca se usa para ajustar el prompt; mide la calidad en correos no vistos.
RETENIDOS = RAIZ / "tests" / "fixtures" / "correos_retenidos.json"


def _plano(texto: str) -> str:
    sin_tilde = "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))
    return " ".join(sin_tilde.casefold().split())


def cargar_casos(ruta: Path = CORREOS) -> list[dict[str, Any]]:
    return json.loads(ruta.read_text(encoding="utf-8"))["casos"]


def solicitud_de(caso: dict[str, Any]) -> Solicitud:
    return Solicitud(correo_original=caso["correo"], mensaje_denegacion=caso.get("mensaje"))


def diferencias(caso: dict[str, Any], extraccion: Extraccion) -> list[str]:
    """Lista vacía si la extracción cumple lo esperado; si no, qué falló."""
    esperado = caso["esperado"]
    problemas = []
    if extraccion.clasificacion != esperado["clasificacion"]:
        problemas.append(f"clasificación {extraccion.clasificacion!r} ≠ {esperado['clasificacion']!r}")
    resultado = procesar(solicitud_de(caso), lambda _s: extraccion)
    if resultado.decision != esperado["decision"]:
        problemas.append(
            f"decisión {resultado.decision!r} ≠ {esperado['decision']!r} (faltantes {resultado.faltantes})"
        )
    if resultado.descartados:
        problemas.append(f"valores que no están en el correo: {resultado.descartados}")
    for campo, valor in esperado["valores"].items():
        obtenido = getattr(resultado.datos, campo)
        if valor is None:
            if obtenido is not None:
                problemas.append(f"{campo}: se esperaba vacío y vino {obtenido.valor!r}")
            continue
        if obtenido is None:
            problemas.append(f"{campo}: falta (se esperaba {valor!r})")
        elif campo == "nit":
            if not mismo_nit(obtenido.valor, valor):
                problemas.append(f"nit {obtenido.valor!r} ≠ {valor!r}")
        elif _plano(obtenido.valor) != _plano(valor):
            problemas.append(f"{campo} {obtenido.valor!r} ≠ {valor!r}")
    return problemas
