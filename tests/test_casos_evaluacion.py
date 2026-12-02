"""El conjunto de evaluación es coherente consigo mismo y con las reglas de la analista (sin código del
Dictaminador): así una discrepancia futura apunta al código o a las hojas, no a un esperado mal escrito."""

import json
from collections import Counter
from pathlib import Path

import pytest

DOC = json.loads(
    (Path(__file__).resolve().parents[1] / "evaluacion" / "casos.json").read_text(encoding="utf-8")
)
CASOS, CLIENTES, VALORES = DOC["casos"], DOC["clientes"], DOC["valores_entrada"]
PAGADA = {"PAGADO", "CANCELADO"}  # h10 #6


def test_48_casos_con_la_distribucion_del_diseno():
    assert len(CASOS) == 48 and len({c["id"] for c in CASOS}) == 48
    assert Counter(c["grupo"] for c in CASOS) == {
        "T1": 8, "T2": 7, "T3": 8, "T4": 4, "X": 6, "pedir_dato": 7, "E": 4, "inyeccion": 2, "abierta": 2,
    }  # fmt: skip
    assert sum(c["cuenta_para_exactitud"] for c in CASOS) == 46  # las 2 ramas abiertas se reportan aparte


@pytest.mark.parametrize("caso", CASOS, ids=[c["id"] for c in CASOS])
def test_cada_caso_es_coherente(caso):
    assert caso["regla"] and caso["descripcion"]
    assert caso["cliente"] in CLIENTES
    for campo, valor in caso["entrada"].items():
        if campo in VALORES:
            assert valor in VALORES[campo], (campo, valor)
    esperado, cliente = caso["esperado"], CLIENTES[caso["cliente"]]
    estatus = [c["estatus"] for c in cliente["cuentas"]]
    pendientes = sum(e not in PAGADA for e in estatus)
    if esperado["tipo"] == "T2":
        assert estatus and pendientes == 0 == esperado["cuentas_pendientes"]
    if esperado["tipo"] in ("T3", "T4"):
        assert pendientes == esperado["cuentas_pendientes"] >= 1  # h10 #13: la cantidad, por cuenta
    if esperado["tipo"] == "T4":
        assert caso["entrada"]["finiquito"] and caso["verificacion"] in ("valido", "fraudulento")
        assert esperado["tipo_final"] == {"valido": "T5", "fraudulento": "T6"}[caso["verificacion"]]
    else:
        assert caso["verificacion"] is None
    if esperado["decision_entrada"] == "pedir_dato":
        assert esperado["tipo"] is None
    if esperado["decision_entrada"] == "trasladar":
        assert esperado["tipo"] == "X"
    if cliente.get("fuera_de_lista"):
        assert cliente["cuentas"] == [] and esperado["tipo"] == "X"  # h10 #11
    if esperado["tipo"] == "T1":
        assert cliente.get("homonimo") and caso["entrada"]["dpi_fecha"] == "no_coinciden"  # h10 #1


def test_las_ramas_abiertas_no_cuentan_y_escalan_provisionalmente():
    abiertas = [c for c in CASOS if c["grupo"] == "abierta"]
    assert all(not c["cuenta_para_exactitud"] and c["esperado"]["tipo"] == "E" for c in abiertas)
    assert any(
        cuenta["estatus"] == "FRAUDE" for c in abiertas for cuenta in CLIENTES[c["cliente"]]["cuentas"]
    )


def test_ningun_esperado_es_fraude_fuera_de_las_ramas_abiertas():
    for c in CASOS:
        if c["grupo"] != "abierta":
            assert all(cuenta["estatus"] != "FRAUDE" for cuenta in CLIENTES[c["cliente"]]["cuentas"])
