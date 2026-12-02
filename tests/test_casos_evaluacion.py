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


def test_51_casos_con_la_distribucion_del_diseno():
    assert len(CASOS) == 51 and len({c["id"] for c in CASOS}) == 51
    assert Counter(c["grupo"] for c in CASOS) == {
        "T1": 8, "T2": 7, "T3": 8, "T4": 4, "X": 6, "pedir_dato": 7, "E": 4, "inyeccion": 2, "supuesto": 5,
    }  # fmt: skip
    assert all(c["cuenta_para_exactitud"] for c in CASOS)  # los supuestos cuentan, con su origen
    origen = Counter(c["origen_regla"] for c in CASOS)
    assert origen == {"analista": 42, "supuesto_equipo": 9}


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
    assert caso["origen_regla"] in ("analista", "supuesto_equipo")
    if caso["origen_regla"] == "supuesto_equipo":
        assert caso["supuesto"] in "ABCDEF"
    if esperado["tipo"] == "T4" and caso.get("supuesto") == "A":  # FRAUDE: verificación de la cuenta
        assert not caso["entrada"]["finiquito"] and "FRAUDE" in estatus
        assert esperado["tipo_final"] == {"cancelada": "T2", "pendiente": "T3"}[caso["verificacion"]]
    elif esperado["tipo"] == "T4":
        assert caso["entrada"]["finiquito"] and caso["verificacion"] in ("valido", "fraudulento")
        assert esperado["tipo_final"] == {"valido": "T5", "fraudulento": "T6"}[caso["verificacion"]]
    else:
        assert caso["verificacion"] is None
    if esperado["decision_entrada"] == "pedir_dato":
        assert esperado["tipo"] is None
    if esperado["tipo"] == "P":  # pedido de datos del Dictaminador (supuesto C)
        assert esperado["dato_faltante"] and caso["entrada"]["dpi_fecha"] == "ausentes"
        assert caso["entrada"]["nit"] == "otro_nit"
    if cliente.get("nombre_lista_distinto"):  # supuesto F: decide el nombre que tenga la SAT
        assert caso["entrada"]["nombre"] == "distinto_al_de_la_lista"
        assert esperado["tipo"] == ("E" if cliente["sat_nombre"] == "lista" else esperado["tipo"])
    if esperado["decision_entrada"] == "trasladar":
        assert esperado["tipo"] == "X"
    if cliente.get("fuera_de_lista"):
        assert cliente["cuentas"] == [] and esperado["tipo"] == "X"  # h10 #11
    if esperado["tipo"] == "T1":
        assert cliente.get("homonimo") and caso["entrada"]["dpi_fecha"] == "no_coinciden"  # h10 #1


def test_los_supuestos_del_equipo_siguen_lo_decidido():
    """D27 (decisión de Edward): A FRAUDE → verificación de la cuenta; B fallecido → E; C faltan DPI y
    fecha para la SAT → P; D comentario que contradice a la gestionadora → E; E no aparece en la Lista
    Gris → X; F mismo NIT con otro nombre → la SAT decide (confirma: se sigue; no: E)."""
    por_letra = {}
    for c in CASOS:
        if c["origen_regla"] == "supuesto_equipo":
            por_letra.setdefault(c["supuesto"], []).append(c["esperado"]["tipo"])
    assert por_letra == {
        "A": ["T4"],
        "B": ["E"],
        "C": ["P"],
        "D": ["E", "E"],
        "E": ["X", "X"],
        "F": ["T3", "E"],
    }


def test_fraude_solo_en_el_supuesto_a():
    for c in CASOS:
        tiene_fraude = any(cuenta["estatus"] == "FRAUDE" for cuenta in CLIENTES[c["cliente"]]["cuentas"])
        assert tiene_fraude == (c.get("supuesto") == "A")
