"""El compose cumple la D26: la API es el único dueño del estado y la interfaz no tiene secretos.

La imagen de pruebas no copia el compose ni .env.example: estas pruebas corren en el job «pruebas».
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[1]
COMPOSE = RAIZ / "docker-compose.yml"

pytestmark = pytest.mark.skipif(
    not COMPOSE.exists(), reason="el compose no está dentro de la imagen de pruebas"
)


@pytest.fixture(scope="module")
def servicios() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_todo_se_publica_solo_en_loopback(servicios):
    for nombre, servicio in servicios.items():
        for puerto in servicio.get("ports", []):
            assert puerto.startswith("127.0.0.1:"), (nombre, puerto)


def test_la_interfaz_no_tiene_secretos_ni_estado(servicios):
    app = servicios["app"]
    assert "env_file" not in app and "volumes" not in app
    entorno = app["environment"]
    assert set(entorno) <= {"UI_BACKEND", "API_URL", "API_KEY", "MLFLOW_PORT"}
    assert entorno.get("UI_BACKEND", "api") == "api"
    secretos = [v for v in entorno if re.search(r"KEY|TOKEN|SECRET", v) and v != "API_KEY"]
    assert secretos == [] and "MLFLOW_TRACKING_URI" not in entorno
    assert entorno["MLFLOW_PORT"] == "${MLFLOW_PORT:-5001}"


def test_la_api_es_la_unica_duena_del_estado(servicios):
    con_estado = [n for n, s in servicios.items() if any(":/app/estado" in v for v in s.get("volumes", []))]
    assert con_estado == ["api"]
    assert "profiles" not in servicios["api"]  # arranca con docker compose up


def test_orden_de_arranque_y_salud(servicios):
    assert servicios["api"]["depends_on"]["mlflow"]["condition"] == "service_healthy"
    assert servicios["app"]["depends_on"]["api"]["condition"] == "service_healthy"
    salud = " ".join(servicios["api"]["healthcheck"]["test"])
    assert "localhost:8000/salud'" in salud  # sin clave


def test_env_example_trae_la_clave_de_ejemplo():
    lineas = (RAIZ / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "API_KEY=cambia-esta-clave-local" in lineas
