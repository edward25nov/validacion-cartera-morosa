"""Genera docs/arquitectura/grafo.md con el diagrama Mermaid sacado del grafo compilado.

El diagrama no se dibuja a mano: sale de ``graph.get_graph().draw_mermaid()``. Una prueba falla
si el archivo no coincide con el código (ejecuta este script para actualizarlo).
"""

from __future__ import annotations

import sys
from pathlib import Path

from validacion.grafo import Agentes, construir_grafo

DESTINO = Path(__file__).resolve().parents[1] / "docs" / "arquitectura" / "grafo.md"


def _sin_logica(*_args):
    raise NotImplementedError("solo se usa para dibujar la estructura")


def generar() -> str:
    grafo = construir_grafo(Agentes(_sin_logica, _sin_logica, _sin_logica, _sin_logica))
    mermaid = grafo.get_graph().draw_mermaid().strip()
    return (
        "# Grafo de agentes\n\n"
        "Generado desde el código con `python scripts/diagrama_grafo.py` (no editar a mano).\n\n"
        "- Agentes: `receptor`, `investigador`, `dictaminador`, `redactor`.\n"
        "- Intervenciones de la analista (interrupciones): `confirmar_entrada` (#0), `revision` (#1), "
        "`espera_verificacion` (#2).\n"
        "- `reclasificacion`: aplica el tipo que corrige la analista en la revisión.\n\n"
        f"```mermaid\n{mermaid}\n```\n"
    )


if __name__ == "__main__":
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_text(generar(), encoding="utf-8")
    print(f"Diagrama escrito en {DESTINO}", file=sys.stderr)
