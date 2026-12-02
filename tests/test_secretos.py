"""Ningún archivo con claves llega a git ni a una imagen: .env y cualquier variante (.env.respaldo-demo…)."""

import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CON_CLAVES = [".env", ".env.respaldo-demo", ".env.local", ".env.produccion"]


@pytest.mark.skipif(
    shutil.which("git") is None or not (RAIZ / ".git").exists(),
    reason="sin repositorio git (imagen de pruebas)",
)
@pytest.mark.parametrize("nombre", CON_CLAVES)
def test_git_ignora_el_env_y_sus_respaldos(nombre):
    r = subprocess.run(["git", "check-ignore", "-q", nombre], cwd=RAIZ, check=False)
    assert r.returncode == 0, f"{nombre} NO está ignorado por git"


@pytest.mark.skipif(
    shutil.which("git") is None or not (RAIZ / ".git").exists(),
    reason="sin repositorio git (imagen de pruebas)",
)
def test_git_no_ignora_el_ejemplo():
    r = subprocess.run(["git", "check-ignore", "-q", ".env.example"], cwd=RAIZ, check=False)
    assert r.returncode == 1  # .env.example sí se versiona


@pytest.mark.skipif(not (RAIZ / ".dockerignore").exists(), reason="sin .dockerignore (imagen de pruebas)")
def test_dockerignore_excluye_el_env_y_sus_respaldos():
    reglas = (RAIZ / ".dockerignore").read_text().splitlines()
    assert ".env" in reglas and ".env.*" in reglas and "!.env.example" in reglas
