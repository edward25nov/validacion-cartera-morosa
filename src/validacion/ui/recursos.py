"""Arma el grafo y el servicio que usa la interfaz, según la configuración del entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from validacion import agentes_demo
from validacion.bitacora import Precios
from validacion.esquemas import Solicitud
from validacion.extractor import ExtraccionLLM, crear_extractor
from validacion.grafo import Agentes, checkpointer_sqlite, construir_grafo
from validacion.modelo import ConfigLLM, ErrorConfiguracion, cargar_config, con_salida_estructurada, crear_llm
from validacion.receptor import Extraccion
from validacion.vision import LecturaCaptura, crear_lector

RAIZ = Path(__file__).resolve().parents[3]
SIN_CLAVE = "Sin clave del modelo: captura manual de los datos en el formulario"


def extractor_manual(_solicitud: Solicitud) -> Extraccion:
    """Sin clave del LLM el flujo sigue: la analista llena el formulario de la interrupción #0."""
    return Extraccion(clasificacion="lista_gris", motivo=SIN_CLAVE)


@dataclass
class Recursos:
    grafo: object
    config: ConfigLLM
    precios: Precios
    agentes: str  # "demo" | "real"
    aviso_llm: str | None  # por qué no hay extractor con LLM, si aplica


def crear_recursos(estado_dir: str | Path, agentes: str = "demo") -> Recursos:
    config = cargar_config()
    aviso, lector = None, None
    try:
        llm = crear_llm(config=config)
        extractor = crear_extractor(con_salida_estructurada(llm, ExtraccionLLM))
        lector = crear_lector(con_salida_estructurada(llm, LecturaCaptura))
    except ErrorConfiguracion as error:
        extractor, aviso = extractor_manual, f"{SIN_CLAVE} ({error})"
    if agentes == "demo":
        investigar, dictaminar, redactar = (
            agentes_demo.investigar,
            agentes_demo.dictaminar,
            agentes_demo.crear_redactar(),
        )
    elif agentes == "real":
        investigar, dictaminar, redactar = agentes_reales(datos_dir())
    else:
        raise ErrorConfiguracion(f"AGENTES={agentes!r} no es válido: usa demo o real")
    grafo = construir_grafo(
        Agentes(extractor, investigar, dictaminar, redactar, lector),
        checkpointer_sqlite(Path(estado_dir) / "checkpoints.sqlite"),
    )
    return Recursos(grafo, config, Precios.leer(RAIZ / "configs" / "precios.yaml"), agentes, aviso)


def estado_dir() -> str:
    return os.getenv("ESTADO_DIR", "estado")


def datos_dir() -> str:
    return os.getenv("DATOS_DIR", str(RAIZ / "datos"))


def agentes_reales(directorio: str | Path):
    """Investigador, Dictaminador y Redactor reales (D27, D28) sobre las fuentes de ``directorio``.

    Las fuentes se leen una vez al crear los recursos. Si faltan los Excel, el error dice cuál y cómo
    generarlos, en lugar de fallar al primer caso.
    """
    from validacion.fuentes import FuenteInvalida, Fuentes, leer_configuracion
    from validacion.investigador import crear_investigar
    from validacion.redactor import crear_redactar
    from validacion.reglas import crear_dictaminar

    try:
        fuentes = Fuentes.cargar(directorio, leer_configuracion(RAIZ / "configs" / "fuentes.yaml"))
    except FuenteInvalida as error:
        raise ErrorConfiguracion(
            f"AGENTES=real necesita las fuentes en {directorio}: {error}. "
            "Genéralas con `docker compose run --rm --build datos`."
        ) from error
    return crear_investigar(fuentes), crear_dictaminar(), crear_redactar()
