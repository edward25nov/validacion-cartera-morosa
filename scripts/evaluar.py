"""Corre los 51 casos de evaluación con los agentes reales y los datos congelados (evaluacion/datos).

    python scripts/evaluar.py                 # modo referencia: solo las reglas, sin LLM ni costo
    python scripts/evaluar.py --modo llm      # Receptor real (Claude): de punta a punta; cuesta dinero
    MLFLOW_TRACKING_URI=http://127.0.0.1:5001 python scripts/evaluar.py --modo llm   # + costo medido

Con MLFLOW_TRACKING_URI, cada caso se cierra y deja su run en el experimento «evaluacion-51» (modo
evaluacion, operador equipo): tokens y costo medidos por caso.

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

EXPERIMENTO = "evaluacion-51"


def costo_medido() -> dict[str, float]:
    """Suma los runs de los casos de esta corrida (los de la última hora del experimento)."""
    import mlflow

    from validacion import bitacora

    hace_una_hora = int((time.time() - 3600) * 1000)
    runs = mlflow.search_runs(
        experiment_ids=[bitacora.experimento_id()],
        filter_string=f"attributes.start_time > {hace_una_hora}",
        output_format="list",
    )
    entrada = sum(r.data.metrics.get("tokens_entrada", 0) for r in runs)
    salida = sum(r.data.metrics.get("tokens_salida", 0) for r in runs)
    costo = sum(r.data.metrics.get("costo_estimado_usd", 0) for r in runs)
    return {
        "runs": len(runs),
        "tokens_entrada": entrada,
        "tokens_salida": salida,
        "costo_usd": round(costo, 5),
        "costo_por_caso_usd": round(costo / len(runs), 6) if runs else 0.0,
    }


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--modo", choices=["referencia", "llm"], default="referencia")
    a = args.parse_args()
    extraer = leer = contexto = precios = None
    con_bitacora = False
    if a.modo == "llm":
        from validacion.extractor import ExtraccionLLM, crear_extractor
        from validacion.modelo import cargar_config, con_salida_estructurada, crear_llm
        from validacion.vision import LecturaCaptura, crear_lector

        config = cargar_config()
        llm = crear_llm(config=config)
        extraer = crear_extractor(con_salida_estructurada(llm, ExtraccionLLM))
        leer = crear_lector(con_salida_estructurada(llm, LecturaCaptura))
        print(f"Receptor real: {config.proveedor} · {config.modelo}")
        from validacion import bitacora
        from validacion.bitacora import Precios
        from validacion.servicio import Contexto

        con_bitacora = bitacora.activar(experimento=EXPERIMENTO)
        if con_bitacora:
            contexto = Contexto.desde_config(config, modo="evaluacion", operador="equipo", agentes="real")
            precios = Precios.leer(RAIZ / "configs" / "precios.yaml")
    inicio = time.perf_counter()
    resultado = resumen(
        evaluar(a.modo, extraer, leer, contexto=contexto, precios=precios, cerrar=con_bitacora)
    )
    if con_bitacora:
        resultado["costo_medido"] = costo_medido()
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
    print(
        "Por grupo:",
        resultado["por_grupo"],
        "· T1–T6 (reglas de la analista):",
        resultado["t1_t6_reglas_analista"],
    )
    if "costo_medido" in resultado:
        print("Costo medido en la bitácora:", resultado["costo_medido"])
    for f in resultado["fallas"]:
        print(f"FALLA {f['caso']}: esperado {f['esperado']}, obtenido {f['obtenido']}. {f['detalle']}")
    print(f"Resultado: {ruta.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
