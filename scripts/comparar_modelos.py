"""Compara modelos del Receptor por OpenRouter (método: docs/evaluacion/comparacion_modelos.md).

Cuesta dinero: requiere OPENROUTER_API_KEY y respeta un tope duro de gasto.

    # corrida seca: 1 correo y 1 captura por modelo
    MLFLOW_TRACKING_URI=http://127.0.0.1:5001 python scripts/comparar_modelos.py --seca

    # corrida completa (3 repeticiones, tope 1 USD)
    MLFLOW_TRACKING_URI=http://127.0.0.1:5001 python scripts/comparar_modelos.py

    # repetir SOLO las llamadas que fallaron por 429 de la pasarela (resultado: «final»; el CSV original
    # se conserva). --gastado-previo suma lo ya gastado para respetar el mismo tope.
    MLFLOW_TRACKING_URI=... python scripts/comparar_modelos.py --repetir-429 \
        docs/evaluacion/comparacion_modelos_completa.csv --gastado-previo 0.283

Escribe el detalle en docs/evaluacion/ (CSV y JSON) y, si hay MLflow, un run por modelo y conjunto en el
experimento «comparacion-modelos-receptor».
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from validacion import comparacion  # noqa: E402
from validacion.bitacora import Precios  # noqa: E402
from validacion.evaluacion_receptor import CORREOS, RETENIDOS, cargar_casos  # noqa: E402
from validacion.extractor import ExtraccionLLM  # noqa: E402
from validacion.modelo import (  # noqa: E402
    cargar_config,
    con_salida_estructurada,
    crear_llm,
    id_openrouter,
    proveedor_inferencia,
)
from validacion.vision import LecturaCaptura  # noqa: E402

MODELOS = ["claude-haiku-5-5", "claude-sonnet-5-5", "qwen/qwen3.8-27b"]
EXPERIMENTO = "comparacion-modelos-receptor"
SALIDA = RAIZ / "docs" / "evaluacion"


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--seca", action="store_true", help="1 correo y 1 captura por modelo")
    args.add_argument("--modelos", nargs="+", default=MODELOS)
    args.add_argument("--repeticiones", type=int, default=3)
    args.add_argument("--tope", type=float, default=1.0, help="tope duro de gasto en USD")
    args.add_argument("--referencia", default="claude-haiku-5-5", help="modelo contra el que se compara")
    args.add_argument("--repetir-429", type=Path, help="CSV de una corrida: repite solo sus filas con 429")
    args.add_argument("--gastado-previo", type=float, default=0.0, help="USD ya gastados contra el tope")
    a = args.parse_args()
    if a.repetir_429:
        previas = comparacion.leer_filas(a.repetir_429)
        # solo hace falta crear los modelos con 429; los demás se conservan tal cual
        a.modelos = list(dict.fromkeys(f.modelo for f in previas if comparacion.es_429(f.problemas)))

    os.environ["PROVEEDOR_LLM"] = "openrouter"  # los tres por la misma pasarela
    config = cargar_config()
    if not config.openrouter_api_key:
        print("Falta OPENROUTER_API_KEY", file=sys.stderr)
        return 2
    precios = Precios.leer(RAIZ / "configs" / "precios.yaml")
    for m in a.modelos:
        if precios.costo("openrouter", m, 1, 1) is None:
            print(
                f"El modelo {m} no tiene precio en configs/precios.yaml: no se corre sin costo",
                file=sys.stderr,
            )
            return 2

    modelos = {}
    for m in a.modelos:
        llm = crear_llm(m, config)
        modelos[m] = (
            con_salida_estructurada(llm, ExtraccionLLM),
            con_salida_estructurada(llm, LecturaCaptura),
        )

    desarrollo, retenido = cargar_casos(CORREOS), cargar_casos(RETENIDOS)
    capturas = list(comparacion.CAPTURAS)
    repeticiones = a.repeticiones
    if a.seca:
        desarrollo, retenido, capturas, repeticiones = desarrollo[:1], [], capturas[:1], 1
    conjuntos = {"desarrollo": desarrollo, "retenido": retenido}

    def costo(modelo: str, entrada: int, salida: int) -> float:
        return precios.costo("openrouter", modelo, entrada, salida) or 0.0

    def mostrar(f: comparacion.Fila) -> None:
        marca = "OK   " if f.ok else "FALLA"
        print(
            f"{marca} {f.modelo:22s} r{f.repeticion} {f.conjunto:10s} {f.caso:28s} "
            f"{f.latencia_seg:5.1f}s {f.tokens_entrada:>5}/{f.tokens_salida:<5} {f.costo_usd:.5f} USD "
            f"{f.problemas[:120]}",
            flush=True,
        )

    presupuesto = comparacion.Presupuesto(a.tope, gastado_usd=a.gastado_previo)
    if a.repetir_429:
        casos = {c["id"]: c for c in desarrollo + retenido}
        con_429 = {f.modelo for f in previas if comparacion.es_429(f.problemas)}
        filas, detenido = comparacion.repetir_429(
            previas, {m: modelos[m] for m in con_429}, casos, presupuesto, costo, al_terminar_fila=mostrar
        )
        repeticiones = max(f.repeticion for f in previas)
    else:
        filas, detenido = comparacion.correr(
            modelos, conjuntos, capturas, repeticiones, presupuesto, costo, mostrar
        )
    res = comparacion.resumen(filas)
    ganador, fallas = (
        (None, {}) if a.seca or a.referencia not in res else comparacion.decidir(res, a.referencia)
    )

    print(f"\nGASTO TOTAL {presupuesto.gastado_usd:.4f} USD (tope {a.tope:.2f})")
    if detenido:
        print(f"DETENIDO: {detenido}. Última fila: {filas[-1].modelo if filas else '—'}")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    if not a.seca:
        print(f"GANADOR: {ganador or 'ninguno cumple: se mantiene la referencia'}")
        for m, motivos in fallas.items():
            print(f"  {m}: {'cumple' if not motivos else '; '.join(motivos)}")

    sufijo = "seca" if a.seca else ("final" if a.repetir_429 else "completa")
    SALIDA.mkdir(parents=True, exist_ok=True)
    detalle = SALIDA / f"comparacion_modelos_{sufijo}.csv"
    with detalle.open("w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=list(comparacion.Fila.__dataclass_fields__))
        escritor.writeheader()
        escritor.writerows(comparacion.filas_como_dicts(filas))
    (SALIDA / f"comparacion_modelos_{sufijo}.json").write_text(
        json.dumps(
            {
                "fecha": datetime.now(UTC).isoformat(timespec="seconds"),
                "modelos": {
                    m: {
                        "id_openrouter": id_openrouter(m),
                        "proveedor": proveedor_inferencia(id_openrouter(m)),
                    }
                    for m in dict.fromkeys(f.modelo for f in filas)
                },
                "repeticiones": repeticiones,
                "tope_usd": a.tope,
                "gastado_usd": presupuesto.gastado_usd,
                "detenido": detenido,
                "resumen": res,
                "ganador": ganador,
                "fallas": fallas,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    registrar_mlflow(filas, res, sufijo, repeticiones, detalle)
    return 0 if not detenido else 1


def registrar_mlflow(filas, res, sufijo, repeticiones, detalle) -> None:
    uri = os.getenv("MLFLOW_TRACKING_URI")
    if not uri:
        print("Sin MLFLOW_TRACKING_URI: no se registra en MLflow")
        return
    import mlflow

    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(EXPERIMENTO)
    for modelo, metricas in res.items():
        id_or = id_openrouter(modelo)
        with mlflow.start_run(run_name=f"{modelo} · {sufijo}"):
            mlflow.set_tags({"corrida": sufijo, "modelo": modelo})
            mlflow.log_params(
                {
                    "modelo": modelo,
                    "id_openrouter": id_or,
                    "proveedor_inferencia": proveedor_inferencia(id_or),
                    "pasarela": "openrouter",
                    "repeticiones": repeticiones,
                }
            )
            mlflow.log_metrics({k: v for k, v in metricas.items() if isinstance(v, int | float)})
            propias = [f for f in filas if f.modelo == modelo]
            ruta = detalle.with_name(f"{detalle.stem}_{modelo.replace('/', '_')}.csv")
            with ruta.open("w", newline="", encoding="utf-8") as archivo:
                escritor = csv.DictWriter(archivo, fieldnames=list(comparacion.Fila.__dataclass_fields__))
                escritor.writeheader()
                escritor.writerows(comparacion.filas_como_dicts(propias))
            mlflow.log_artifact(str(ruta), artifact_path="detalle")
            ruta.unlink()


if __name__ == "__main__":
    sys.exit(main())
