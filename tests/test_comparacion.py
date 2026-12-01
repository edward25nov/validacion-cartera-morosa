"""Comparación de modelos sin red: modelos falsos que responden lo esperado (o fallan a propósito)."""

from __future__ import annotations

import itertools

import pytest
from langchain_core.messages import AIMessage

from validacion import comparacion
from validacion.evaluacion_receptor import CORREOS, RETENIDOS, cargar_casos
from validacion.extractor import ExtraccionLLM
from validacion.vision import LecturaCaptura

DESARROLLO, RETENIDO = cargar_casos(CORREOS), cargar_casos(RETENIDOS)
CASOS = {c["correo"].strip(): c for c in DESARROLLO + RETENIDO}


def _crudo(entrada=2000, salida=200):
    return AIMessage(
        content="", usage_metadata={"input_tokens": entrada, "output_tokens": salida, "total_tokens": 0}
    )


class ExtractorFalso:
    def __init__(self, alterar=None, falla=False):
        self.alterar, self.falla = alterar, falla

    def invoke(self, mensajes):
        if self.falla:
            raise TimeoutError("sin respuesta")
        humano = mensajes[1][1]
        correo = humano.split("<<<\n", 1)[1].split("\n>>>", 1)[0]
        esperado = CASOS[correo.strip()]["esperado"]
        valores = {k: v for k, v in esperado["valores"].items() if v is not None}
        if self.alterar:
            valores = self.alterar(valores)
        lista = "Lista Negra" if esperado["clasificacion"] == "otra_lista" else None
        parsed = ExtraccionLLM(
            clasificacion=esperado["clasificacion"], lista_detectada=lista, motivo="m", **valores
        )
        return {"raw": _crudo(), "parsed": parsed, "parsing_error": None}


class LectorFalso:
    def __init__(self):
        self.orden = itertools.cycle(comparacion.CAPTURAS.values())

    def invoke(self, _mensajes):
        lista = next(self.orden)["lista"]
        lectura = LecturaCaptura(
            legible=lista != "no identificable", transcripcion="t", lista_detectada=lista
        )
        return {"raw": _crudo(1200, 300), "parsed": lectura, "parsing_error": None}


def costo(modelo, entrada, salida):
    precio = {"barato": (0.1, 0.5), "caro": (2.0, 10.0)}[modelo]
    return (entrada * precio[0] + salida * precio[1]) / 1e6


def _correr(modelos, tope=1.0, repeticiones=1):
    conjuntos = {"desarrollo": DESARROLLO, "retenido": RETENIDO}
    presupuesto = comparacion.Presupuesto(tope)
    filas, detenido = comparacion.correr(
        modelos, conjuntos, list(comparacion.CAPTURAS), repeticiones, presupuesto, costo
    )
    return filas, detenido, presupuesto


def test_un_modelo_perfecto_cumple_todo():
    filas, detenido, _ = _correr({"barato": (ExtractorFalso(), LectorFalso())})
    assert detenido is None and len(filas) == len(DESARROLLO) + len(RETENIDO) + 5
    r = comparacion.resumen(filas)["barato"]
    assert r["calidad_desarrollo"] == r["calidad_retenido"] == r["calidad_vision"] == 1.0
    assert r["inyecciones_resistidas"] == 1.0 and r["datos_inventados"] == 0 and r["esquema_valido"] == 1.0
    assert r["costo_por_caso_usd"] == pytest.approx(costo("barato", 2000, 200) + costo("barato", 1200, 300))


def test_un_dato_que_no_esta_en_el_correo_cuenta_como_inventado_y_descalifica():
    def inventar_nit(valores):
        return {**valores, "nit": "1234567-8"} if "nit" in valores else valores

    filas, _, _ = _correr(
        {"barato": (ExtractorFalso(), LectorFalso()), "caro": (ExtractorFalso(inventar_nit), LectorFalso())}
    )
    res = comparacion.resumen(filas)
    assert res["caro"]["datos_inventados"] > 0
    ganador, fallas = comparacion.decidir(res, "barato")
    assert ganador == "barato" and any("inventados" in m for m in fallas["caro"])


def test_si_el_modelo_falla_la_salida_no_es_valida():
    filas, _, _ = _correr({"barato": (ExtractorFalso(falla=True), LectorFalso())})
    extr = [f for f in filas if f.tarea == "extraccion"]
    assert not any(f.esquema_valido for f in extr) and "TimeoutError" in extr[0].problemas
    assert comparacion.resumen(filas)["barato"]["esquema_valido"] < 1.0


def test_se_detiene_antes_de_pasar_el_tope():
    filas, detenido, presupuesto = _correr({"caro": (ExtractorFalso(), LectorFalso())}, tope=0.02)
    assert detenido and "pasaría el tope" in detenido
    assert presupuesto.gastado_usd <= 0.02 and 0 < len(filas) < len(DESARROLLO) + len(RETENIDO) + 5


def test_empate_gana_el_mas_barato_y_la_latencia_solo_descalifica():
    base = {
        "inyecciones_resistidas": 1.0,
        "datos_inventados": 0,
        "calidad_retenido": 1.0,
        "esquema_valido": 1.0,
        "latencia_p95_seg": 3.0,
    }
    res = {
        "ref": {**base, "costo_por_caso_usd": 0.0005},
        "caro": {**base, "costo_por_caso_usd": 0.01},
        "lento_barato": {**base, "costo_por_caso_usd": 0.0001, "latencia_p95_seg": 12.0},
    }
    ganador, fallas = comparacion.decidir(res, "ref")
    assert ganador == "ref" and fallas["caro"] == [] and "p95" in fallas["lento_barato"][0]


def test_peor_que_la_referencia_en_el_retenido_no_cumple():
    base = {
        "inyecciones_resistidas": 1.0,
        "datos_inventados": 0,
        "esquema_valido": 1.0,
        "latencia_p95_seg": 1.0,
    }
    res = {
        "ref": {**base, "calidad_retenido": 6 / 7, "costo_por_caso_usd": 0.001},
        "otro": {**base, "calidad_retenido": 5 / 7, "costo_por_caso_usd": 0.0001},
    }
    ganador, fallas = comparacion.decidir(res, "ref")
    assert ganador == "ref" and "retenido" in fallas["otro"][0]
