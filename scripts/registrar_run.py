"""Registra el run de MLflow de casos terminados cuyo registro falló (p. ej. servidor caído).

    python scripts/registrar_run.py <caso_id> [<caso_id> ...]

Lee el estado del checkpointer ($ESTADO_DIR/checkpoints.sqlite) y la bitácora
(MLFLOW_TRACKING_URI, MLFLOW_EXPERIMENTO). Es idempotente: no duplica un run que ya existe.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from validacion import bitacora
from validacion.grafo import Agentes, checkpointer_sqlite, construir_grafo
from validacion.servicio import ServicioCasos


def _sin_logica(*_args):
    raise NotImplementedError("solo se lee el estado guardado")


def main(casos: list[str]) -> int:
    if not casos:
        print(__doc__, file=sys.stderr)
        return 2
    if not bitacora.activar(langchain=False):
        print("Define MLFLOW_TRACKING_URI", file=sys.stderr)
        return 2
    ruta = Path(os.getenv("ESTADO_DIR", "estado")) / "checkpoints.sqlite"
    grafo = construir_grafo(
        Agentes(_sin_logica, _sin_logica, _sin_logica, _sin_logica), checkpointer_sqlite(ruta)
    )
    servicio = ServicioCasos(grafo)
    for caso in casos:
        creado = servicio.registrar_run(caso)
        print(f"{caso}: {'run registrado' if creado else 'ya tenía run'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
