"""Corre los 51 casos de evaluación con los agentes reales y los datos congelados (evaluacion/datos).

    python scripts/evaluar.py                 # modo referencia: solo las reglas, sin LLM ni costo
    python scripts/evaluar.py --modo llm      # Receptor real (Claude): de punta a punta; cuesta dinero

Imprime la exactitud total, la de las reglas validadas por la analista y la de los supuestos del equipo
(D27), por grupo, y cada falla con el detalle. Guarda el resultado en evaluacion/resultados_<modo>.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from validacion.evaluacion import evaluar, resumen  # noqa: E402


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--modo", choices=["referencia", "llm"], default="referencia")
    a = args.parse_args()
    extraer = leer = None
    if a.modo == "llm":
        from validacion.extractor import ExtraccionLLM, crear_extractor
        from validacion.modelo import cargar_config, con_salida_estructurada, crear_llm
        from validacion.vision import LecturaCaptura, crear_lector

        config = cargar_config()
        llm = crear_llm(config=config)
        extraer = crear_extractor(con_salida_estructurada(llm, ExtraccionLLM))
        leer = crear_lector(con_salida_estructurada(llm, LecturaCaptura))
        print(f"Receptor real: {config.proveedor} · {config.modelo}")
    inicio = time.perf_counter()
    resultado = resumen(evaluar(a.modo, extraer, leer))
    resultado.update(modo=a.modo, fecha=datetime.now(UTC).isoformat(timespec="seconds"))
    resultado["segundos"] = round(time.perf_counter() - inicio, 1)
    ruta = RAIZ / "evaluacion" / f"resultados_{a.modo}.json"
    ruta.write_text(json.dumps(resultado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def pct(x: float | None) -> str:
        return "—" if x is None else f"{x:.1%}"

    print(
        f"{resultado['casos']} casos · total {pct(resultado['exactitud_total'])} · reglas de la analista "
        f"{pct(resultado['exactitud_reglas_analista'])} · supuestos del equipo "
        f"{pct(resultado['exactitud_supuestos_equipo'])} · {resultado['segundos']} s"
    )
    print("Por grupo:", resultado["por_grupo"])
    for f in resultado["fallas"]:
        print(f"FALLA {f['caso']}: esperado {f['esperado']}, obtenido {f['obtenido']}. {f['detalle']}")
    print(f"Resultado: {ruta.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
