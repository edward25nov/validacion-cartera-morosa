"""Datos sintéticos congelados (D13) y evaluación de las reglas con la extracción de referencia."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from openpyxl import load_workbook

from validacion.evaluacion import DATOS, evaluar, resumen
from validacion.generador import escribir, generar
from validacion.nit import validar_nit

MANIFIESTO = DATOS / "MANIFIESTO.sha256"


def _celdas(ruta: Path) -> list[tuple]:
    return list(load_workbook(ruta, read_only=True).active.iter_rows(values_only=True))


def test_los_datos_congelados_no_cambiaron():
    for linea in MANIFIESTO.read_text().splitlines():
        huella, nombre = linea.split("  ", 1)
        assert hashlib.sha256((DATOS / nombre).read_bytes()).hexdigest() == huella, nombre


def test_regenerar_con_la_semilla_da_los_mismos_valores(tmp_path):
    escribir(generar(), tmp_path)
    for linea in MANIFIESTO.read_text().splitlines():
        nombre = linea.split("  ", 1)[1]
        if nombre.endswith(".xlsx"):
            assert _celdas(tmp_path / nombre) == _celdas(DATOS / nombre), nombre
        else:
            assert json.loads((tmp_path / nombre).read_text()) == json.loads((DATOS / nombre).read_text())


def test_los_datos_cumplen_lo_que_dijo_la_analista():
    lista = _celdas(DATOS / "sinteticos" / "lista_gris.xlsx")
    encabezados, filas = lista[0], lista[1:]
    assert "Apellido de casada" not in encabezados  # h10 #3
    nit = encabezados.index("NIT")
    assert all(validar_nit(f[nit]).valido and "-" in f[nit] for f in filas)  # h10 #10
    estatus = set()
    for i in (1, 2, 3):
        gest = _celdas(DATOS / "sinteticos" / f"gestionadora_{i}.xlsx")
        assert gest[0] == _celdas(DATOS / "sinteticos" / "gestionadora_1.xlsx")[0]  # mismas columnas (h10 #6)
        estatus |= {f[gest[0].index("Estatus")] for f in gest[1:]}
    assert estatus <= {"PAGADO", "CANCELADO", "FRAUDE"}


def test_los_correos_no_traen_numeros_de_cuenta():
    lista = _celdas(DATOS / "sinteticos" / "lista_gris.xlsx")
    cuenta = lista[0].index("Número de cuenta")
    cuentas = {f[cuenta].lstrip("0") for f in lista[1:]}
    entradas = json.loads((DATOS / "entradas.json").read_text())
    assert not any(c in e["correo"] for e in entradas.values() for c in cuentas)


@pytest.fixture(scope="module")
def evaluacion_de_referencia():
    return resumen(evaluar("referencia"))


def test_la_evaluacion_de_referencia_acierta_los_51_casos(evaluacion_de_referencia):
    """Con la extracción correcta, las reglas dan el esperado que salió de las hojas en todos los casos."""
    r = evaluacion_de_referencia
    assert r["casos"] == 51 and r["fallas"] == []
    assert r["exactitud_reglas_analista"] == r["exactitud_supuestos_equipo"] == 1.0
