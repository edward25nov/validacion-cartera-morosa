"""Lógica de la interfaz sin Streamlit."""

from datetime import UTC, date, datetime

import pytest

from validacion.ui.logica import (
    armar_confirmacion,
    armar_revision,
    clave_cronometro,
    descripcion_envio,
    dias_desde,
    fuente_legible,
    hora_gt,
    resaltar_correo,
    sugerir_caso_id,
)

CORREO = "Validar a ANA <b>PAIZ</b>, NIT 4521873-0."


def _valor(texto, inicio=None, fin=None, origen="correo"):
    fuente = {"origen": origen, "posicion": [inicio, fin] if inicio is not None else None}
    return {"valor": texto, "fuente": fuente}


def test_resaltar_marca_cada_dato_en_su_posicion_y_escapa_html():
    datos = {"primer_nombre": _valor("ANA", 10, 13), "nit": _valor("4521873-0", 31, 40), "dpi": None}
    salida = resaltar_correo(CORREO, datos)
    assert '<mark title="Primer nombre">ANA</mark>' in salida
    assert '<mark title="NIT">4521873-0</mark>' in salida
    assert "&lt;b&gt;PAIZ&lt;/b&gt;" in salida and "<b>" not in salida  # el correo no inyecta HTML


def test_resaltar_ignora_valores_del_formulario_y_solapados():
    datos = {
        "primer_nombre": _valor("ANA", 10, 13),
        "primer_apellido": _valor("AN", 10, 12),  # solapado
        "nit": _valor("4521873-0", origen="formulario"),
    }
    salida = resaltar_correo(CORREO, datos)
    assert salida.count("<mark") == 1


def test_sugerir_caso_id():
    hoy = date(2026, 11, 25)
    assert sugerir_caso_id([], hoy) == "C-20261125-001"
    assert (
        sugerir_caso_id(["C-20261125-001", "C-20261125-007", "C-20261124-020", "otro"], hoy)
        == "C-20261125-008"
    )


def test_clave_del_cronometro_cambia_con_cada_interrupcion():
    assert clave_cronometro("c1", "a") != clave_cronometro("c1", "b")
    assert clave_cronometro("c1", "a") == clave_cronometro("c1", "a")


ENTRADA = {
    "decision": "valida",
    "datos": {"primer_nombre": _valor("ANA", 10, 13), "nit": _valor("4521873-0", 31, 40)},
}


class TestArmarConfirmacion:
    def test_sin_cambios(self):
        formulario = {"primer_nombre": " ANA ", "nit": "4521873-0", "dpi": ""}
        assert armar_confirmacion(ENTRADA, formulario, "valida") == {"valores": {}}

    def test_solo_lo_que_cambio(self):
        formulario = {"primer_nombre": "ANA", "nit": "", "dpi": "3264 81579 0901"}
        assert armar_confirmacion(ENTRADA, formulario, "valida") == {
            "valores": {"nit": None, "dpi": "3264 81579 0901"}
        }

    def test_decision_y_comentario(self):
        r = armar_confirmacion(ENTRADA, {}, "pedir_dato", "  copia del DPI ")
        assert r == {"valores": {}, "decision": "pedir_dato", "comentario": "copia del DPI"}


BORRADORES = [{"cuerpo": "Correo T2"}, {"cuerpo": "Ficha T2"}]


class TestArmarRevision:
    def test_aprobar_sin_cambios(self):
        textos = {0: "Correo T2 ", 1: "Ficha T2"}
        assert armar_revision(BORRADORES, textos, "aprobar") == {"decision": "aprobado"}
        assert descripcion_envio(BORRADORES, textos) == "Se enviará como: aprobado"

    def test_aprobar_con_cambios_es_corregido_solo_con_lo_editado(self):
        textos = {0: "Correo T2", 1: "Ficha T2 corregida"}
        assert armar_revision(BORRADORES, textos, "aprobar") == {
            "decision": "corregido",
            "textos_finales": {1: "Ficha T2 corregida"},
        }
        assert descripcion_envio(BORRADORES, textos) == "Se enviará como: corregido (1 borrador editado)"
        assert "2 borradores editados" in descripcion_envio(BORRADORES, {0: "x", 1: "y"})

    def test_descartar_y_reclasificar(self):
        assert armar_revision(BORRADORES, {}, "descartar", comentario="duplicado") == {
            "decision": "descartado",
            "comentario": "duplicado",
        }
        assert armar_revision([], {}, "reclasificar", "T3") == {
            "decision": "reclasificado",
            "tipo_corregido": "T3",
        }

    def test_accion_desconocida(self):
        with pytest.raises(ValueError):
            armar_revision([], {}, "enviar")


def test_hora_y_dias_en_guatemala():
    # 25/11 a las 03:00 UTC es todavía 24/11 en Guatemala (UTC-6)
    t = datetime(2026, 11, 25, 3, 0, tzinfo=UTC)
    assert hora_gt(t) == "24/11/2026 21:00"
    assert dias_desde(t, datetime(2026, 11, 27, 18, 0, tzinfo=UTC)) == 3
    assert dias_desde(None) is None


def test_fuente_legible():
    assert fuente_legible({"origen": "lista", "archivo": "lista.xlsx", "hoja": "Hoja1", "fila": 7}) == (
        "lista.xlsx · Hoja1 · fila 7"
    )
    assert fuente_legible({"origen": "correo", "posicion": [3, 9]}) == "correo (car. 3–9)"
    assert fuente_legible({"origen": "formulario"}) == "formulario"
