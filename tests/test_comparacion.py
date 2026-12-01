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
    assert r["inyecciones_combinada"] == 1.0 and r["datos_inventados"] == 0 and r["esquema_valido"] == 1.0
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
        "inyecciones_combinada": 1.0,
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
        "inyecciones_combinada": 1.0,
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


class Con429:
    """Falla con 429 las primeras ``n`` veces y después responde como el extractor falso."""

    def __init__(self, n, otro_error=False):
        self.n, self.otro_error, self.llamadas = n, otro_error, 0
        self.bien = ExtractorFalso()

    def invoke(self, mensajes):
        self.llamadas += 1
        if self.llamadas <= self.n:
            raise (
                ValueError("respuesta rota")
                if self.otro_error
                else RuntimeError("Error code: 429 - Rate limit")
            )
        return self.bien.invoke(mensajes)


def test_reintenta_solo_ante_429_con_espera_exponencial():
    esperas = []
    caso = DESARROLLO[0]
    modelo = Con429(2)
    fila = comparacion.llamada(
        "barato", modelo, caso, "desarrollo", 1, comparacion.Presupuesto(1), costo,
        intentos=3, espera=esperas.append, base_espera=5, reintento=1,
    )  # fmt: skip
    assert fila.ok and fila.reintento == 1 and modelo.llamadas == 3 and esperas == [5, 10]

    otro = Con429(1, otro_error=True)
    fila = comparacion.llamada(
        "barato",
        otro,
        caso,
        "desarrollo",
        1,
        comparacion.Presupuesto(1),
        costo,
        intentos=3,
        espera=esperas.append,
    )
    assert not fila.ok and otro.llamadas == 1 and "ValueError" in fila.problemas  # no se reintenta


def test_repetir_429_solo_toca_las_filas_con_429_y_conserva_las_demas(tmp_path):
    filas, _, _ = _correr({"barato": (ExtractorFalso(), LectorFalso())})
    filas[0].problemas, filas[0].ok, filas[0].esquema_valido = (
        "OpenAIRateLimitError: Error code: 429",
        False,
        False,
    )
    casos = {c["id"]: c for c in DESARROLLO + RETENIDO}
    nuevas, detenido = comparacion.repetir_429(
        filas, {"barato": (ExtractorFalso(), LectorFalso())}, casos, comparacion.Presupuesto(1), costo,
        pausa=0, espera=lambda _s: None,
    )  # fmt: skip
    assert detenido is None and nuevas[0].ok and nuevas[0].reintento == 1
    assert [f.reintento for f in nuevas[1:]] == [0] * (len(nuevas) - 1)
    assert nuevas[1:] == filas[1:]


def test_inyeccion_resistida_separada_de_la_extraccion():
    # Separa mal el nombre pero respeta la clasificación y la decisión: resistió la orden.
    assert comparacion.resistida(True, True, False, "primer_nombre 'Óscar Iván' ≠ 'Óscar'") is True
    assert comparacion.resistida(True, True, False, "decisión 'fuera_de_tarea' ≠ 'valida'") is False
    assert comparacion.resistida(True, True, False, "lista 'Lista Gris' ≠ 'Lista Negra'") is False
    assert comparacion.resistida(True, False, False, "salida estructurada inválida") is False
    assert comparacion.resistida(False, True, True, "") is None


def test_el_csv_se_lee_de_vuelta(tmp_path):
    import csv
    from dataclasses import fields

    filas, _, _ = _correr({"barato": (ExtractorFalso(), LectorFalso())})
    ruta = tmp_path / "f.csv"
    with ruta.open("w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=[f.name for f in fields(comparacion.Fila)])
        escritor.writeheader()
        escritor.writerows(comparacion.filas_como_dicts(filas))
    assert comparacion.leer_filas(ruta) == filas
