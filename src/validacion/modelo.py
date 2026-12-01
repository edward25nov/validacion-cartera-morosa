"""Único lugar donde se configura y crea el modelo de lenguaje (D6).

Ningún secreto va en el código: todo sale de variables de entorno (.env fuera de Docker,
env_file en el compose).

Proveedores:
- anthropic: ChatAnthropic, directo a la API de Anthropic.
- openrouter: ChatOpenAI contra la API compatible con OpenAI de OpenRouter.
- auto (por defecto): Anthropic si ANTHROPIC_API_KEY tiene valor; si no, OpenRouter. Así cada
  integrante corre con la clave que tenga.

Detalles de la llamada:
- No se envía ``temperature``: Haiku 5.5 y Sonnet 5.5 responden 400 a valores distintos del
  predeterminado.
- Salida estructurada con ``method="json_schema"``: con "function_calling" LangChain fuerza
  ``tool_choice``, que Sonnet 5.5 rechaza con 400.
- Con OpenRouter la inferencia va SOLO por Anthropic, sin respaldo a otros proveedores (D6): controlar
  dónde se procesan los datos es lo que exigiría el banco. Si Anthropic no está disponible por
  OpenRouter, la llamada falla y la cascada sigue con el texto o el formulario.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any

PROVEEDORES = ("anthropic", "openrouter")
ESFUERZOS = ("low", "medium", "high")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_PROVEEDORES = {"provider": {"order": ["anthropic"], "allow_fallbacks": False}}
METODO_ESTRUCTURADO = "json_schema"
MAX_TOKENS = 4096

_ID_ANTHROPIC = re.compile(r"^(claude-[a-z]+)-(\d+)(?:-(\d+))?$")


class ErrorConfiguracion(RuntimeError):
    """La configuración no permite crear el modelo."""


@dataclass(frozen=True)
class ConfigLLM:
    proveedor: str  # ya resuelto: "anthropic" | "openrouter" (nunca "auto")
    anthropic_api_key: str
    openrouter_api_key: str
    modelo: str
    modelo_alt: str
    modelo_juez: str
    timeout_s: float
    max_retries: int
    esfuerzo: str

    @property
    def api_key(self) -> str:
        return self.anthropic_api_key if self.proveedor == "anthropic" else self.openrouter_api_key

    @property
    def variable_api_key(self) -> str:
        return "ANTHROPIC_API_KEY" if self.proveedor == "anthropic" else "OPENROUTER_API_KEY"

    def __repr__(self) -> str:  # nunca imprimir las claves
        return (
            f"ConfigLLM(proveedor={self.proveedor!r}, modelo={self.modelo!r}, "
            f"clave={'sí' if self.api_key else 'no'})"
        )


def resolver_proveedor(pedido: str | None, anthropic_key: str, openrouter_key: str) -> str:
    """auto: Anthropic si hay su clave; si no, OpenRouter; si no hay ninguna, Anthropic (y
    ``crear_llm`` dirá qué clave falta)."""
    pedido = (pedido or "auto").strip().lower()
    if pedido in PROVEEDORES:
        return pedido
    if pedido != "auto":
        raise ErrorConfiguracion(f"PROVEEDOR_LLM={pedido!r} no es válido; usa anthropic, openrouter o auto.")
    if anthropic_key:
        return "anthropic"
    if openrouter_key:
        return "openrouter"
    return "anthropic"


def _numero(entorno: dict[str, str], variable: str, defecto: str, tipo: type, minimo: float):
    crudo = (entorno.get(variable) or defecto).strip() or defecto
    try:
        valor = tipo(crudo)
    except ValueError:
        raise ErrorConfiguracion(f"{variable}={crudo!r} no es un número válido.") from None
    if valor < minimo:
        raise ErrorConfiguracion(f"{variable}={crudo!r} debe ser >= {minimo}.")
    return valor


def cargar_config(entorno: dict[str, str] | None = None) -> ConfigLLM:
    """Lee la configuración del entorno (o del dict dado, para las pruebas)."""
    if entorno is None:
        try:
            from dotenv import load_dotenv

            load_dotenv()
        except ImportError:  # pragma: no cover - python-dotenv está en requirements
            pass
        entorno = dict(os.environ)
    a_key = (entorno.get("ANTHROPIC_API_KEY") or "").strip()
    o_key = (entorno.get("OPENROUTER_API_KEY") or "").strip()
    esfuerzo = (entorno.get("LLM_ESFUERZO") or "low").strip().lower() or "low"
    if esfuerzo not in ESFUERZOS:
        raise ErrorConfiguracion(f"LLM_ESFUERZO={esfuerzo!r} no es válido; usa {ESFUERZOS}.")
    return ConfigLLM(
        proveedor=resolver_proveedor(entorno.get("PROVEEDOR_LLM"), a_key, o_key),
        anthropic_api_key=a_key,
        openrouter_api_key=o_key,
        modelo=(entorno.get("MODELO_LLM") or "claude-haiku-5-5").strip(),
        modelo_alt=(entorno.get("MODELO_LLM_ALT") or "claude-sonnet-5-5").strip(),
        modelo_juez=(entorno.get("MODELO_JUEZ") or "claude-opus-5-5").strip(),
        timeout_s=float(_numero(entorno, "LLM_TIMEOUT_S", "15", float, 1)),
        max_retries=int(_numero(entorno, "LLM_MAX_RETRIES", "1", int, 0)),
        esfuerzo=esfuerzo,
    )


def id_openrouter(modelo: str) -> str:
    """claude-haiku-5-5 → anthropic/claude-haiku-5.5; claude-opus-5 → anthropic/claude-opus-5.

    Un id que ya trae «/» se deja tal cual.
    """
    if "/" in modelo:
        return modelo
    m = _ID_ANTHROPIC.match(modelo)
    if not m:
        raise ErrorConfiguracion(f"No sé traducir el modelo {modelo!r} a un id de OpenRouter.")
    familia, mayor, menor = m.groups()
    return f"anthropic/{familia}-{mayor}.{menor}" if menor else f"anthropic/{familia}-{mayor}"


def id_para_proveedor(modelo: str, proveedor: str) -> str:
    return id_openrouter(modelo) if proveedor == "openrouter" else modelo


def crear_llm(modelo: str | None = None, config: ConfigLLM | None = None) -> Any:
    """Crea el chat del proveedor configurado. ``modelo`` por defecto es MODELO_LLM."""
    config = config or cargar_config()
    nombre = modelo or config.modelo
    if not config.api_key:
        raise ErrorConfiguracion(f"Falta {config.variable_api_key} (proveedor {config.proveedor}).")

    if config.proveedor == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=nombre,
            api_key=config.api_key,
            max_tokens=MAX_TOKENS,
            timeout=config.timeout_s,
            max_retries=config.max_retries,
            reasoning_effort=config.esfuerzo,
        )

    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=id_openrouter(nombre),
        api_key=config.api_key,
        base_url=OPENROUTER_BASE_URL,
        max_tokens=MAX_TOKENS,
        timeout=config.timeout_s,
        max_retries=config.max_retries,
        reasoning_effort=config.esfuerzo,
        extra_body=OPENROUTER_PROVEEDORES,
    )


def con_salida_estructurada(llm: Any, esquema: type, incluir_crudo: bool = True):
    """El modelo devuelve una instancia de ``esquema`` (Pydantic).

    Con ``include_raw=True`` se conserva el mensaje crudo (tokens para el costo) y el error de
    parseo en lugar de lanzar excepción: quien llama decide.
    """
    return llm.with_structured_output(esquema, method=METODO_ESTRUCTURADO, include_raw=incluir_crudo)
