"""Suma tokens y costo de los casos de la demo en MLflow. Corre en el contenedor de la API, que es el
único con acceso a la bitácora (D26):

    docker compose exec -T api python - < scripts/resumen_demo.py
    docker compose exec -T -e PREFIJO=EQUIPO api python - < scripts/resumen_demo.py
"""

from __future__ import annotations

import os

import mlflow

PREFIJO = os.getenv("PREFIJO", "DEMO")

mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
experimento = mlflow.get_experiment_by_name(os.getenv("MLFLOW_EXPERIMENTO", "validacion-cartera-morosa"))
runs = mlflow.search_runs(
    experiment_ids=[experimento.experiment_id],
    filter_string=f"tags.caso_id LIKE '{PREFIJO}-%'",
    output_format="list",
)
entrada = sum(r.data.metrics.get("tokens_entrada", 0) for r in runs)
salida = sum(r.data.metrics.get("tokens_salida", 0) for r in runs)
costo = sum(r.data.metrics.get("costo_estimado_usd", 0) for r in runs)
print(
    f"RESUMEN {len(runs)} casos con run · tokens {entrada:.0f} / {salida:.0f} · costo {costo:.5f} USD",
    flush=True,
)
