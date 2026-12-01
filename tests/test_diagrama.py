import importlib.util
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def test_el_diagrama_de_la_documentacion_coincide_con_el_grafo():
    spec = importlib.util.spec_from_file_location("diagrama_grafo", RAIZ / "scripts" / "diagrama_grafo.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    archivo = RAIZ / "docs" / "arquitectura" / "grafo.md"
    assert archivo.read_text(encoding="utf-8") == modulo.generar(), (
        "docs/arquitectura/grafo.md está desactualizado: corre python scripts/diagrama_grafo.py"
    )
