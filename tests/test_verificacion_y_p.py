"""Pausa #2 según qué se verifica (motivo_verificacion) y reclasificación desde/hacia P (D27)."""

from __future__ import annotations

import pytest

from tests.test_grafo import APROBAR, CONFIRMAR, CORREO, Falsos, nuevo
from validacion.esquemas import Dictamen, Revision, Solicitud, TipoCaso
from validacion.servicio import Contexto, ServicioCasos


class ConMotivo(Falsos):
    """T4 por fraude (cancelada/pendiente) o P (pedido de datos) según ``salida``."""

    def __init__(self, salida: str):
        super().__init__()
        self.salida = salida

    def dictaminar(self, datos, evidencia, verificacion):
        if self.salida == "P":
            return Dictamen(tipo=TipoCaso.P, reglas_aplicadas=["ID-SIN-DPI-FECHA"], justificacion="j",
                            dato_faltante="el DPI y la fecha de nacimiento")  # fmt: skip
        if verificacion is None:
            return Dictamen(tipo=TipoCaso.T4, reglas_aplicadas=["GE-FRAUDE"], justificacion="j",
                            motivo_verificacion="fraude")  # fmt: skip
        tipo = TipoCaso.T2 if verificacion == "cancelada" else TipoCaso.T3
        return Dictamen(tipo=tipo, reglas_aplicadas=["V"], justificacion="j")


def iniciado(falsos) -> ServicioCasos:
    servicio = ServicioCasos(nuevo(falsos), Contexto(modo="demo"))
    servicio.iniciar("c", Solicitud(correo_original=CORREO, mensaje_denegacion="Lista Gris"))
    servicio.reanudar("c", CONFIRMAR)
    return servicio


def test_t4_por_fraude_acepta_cancelada_y_rechaza_valido():
    servicio = iniciado(ConMotivo("fraude"))
    pausa = servicio.reanudar("c", APROBAR).pausa
    assert pausa["tipo"] == "verificacion_finiquito" and pausa["dictamen"]["motivo_verificacion"] == "fraude"
    pausa = servicio.reanudar("c", "valido").pausa  # «valido» es de un finiquito, no de una cuenta
    assert pausa["tipo"] == "verificacion_finiquito" and "cancelada o pendiente" in pausa["error"]
    pausa = servicio.reanudar("c", "cancelada").pausa
    assert pausa["tipo"] == "revision" and pausa["dictamen"]["tipo"] == "T2"


def test_t4_por_finiquito_sigue_aceptando_solo_valido_o_fraudulento():
    servicio = iniciado(Falsos(tipo=TipoCaso.T4))
    servicio.reanudar("c", APROBAR)
    pausa = servicio.reanudar("c", "cancelada").pausa
    assert pausa["tipo"] == "verificacion_finiquito" and "valido o fraudulento" in pausa["error"]
    assert servicio.reanudar("c", "valido").pausa["dictamen"]["tipo"] == "T5"


def test_desde_p_se_puede_reclasificar():
    servicio = iniciado(ConMotivo("P"))
    assert servicio.pausa_pendiente("c")["dictamen"]["tipo"] == "P"
    pausa = servicio.reanudar("c", {"decision": "reclasificado", "tipo_corregido": "T1"}).pausa
    assert pausa["tipo"] == "revision" and pausa["dictamen"]["tipo"] == "T1"


def test_hacia_p_no_se_reclasifica():
    with pytest.raises(ValueError, match="hacia P"):
        Revision(decision="reclasificado", tipo_corregido=TipoCaso.P)
    servicio = iniciado(Falsos(tipo=TipoCaso.T3))
    pausa = servicio.reanudar("c", {"decision": "reclasificado", "tipo_corregido": "P"}).pausa
    assert pausa["tipo"] == "revision" and "hacia P" in pausa["error"]


def test_reclasificar_a_t4_queda_como_verificacion_de_finiquito():
    servicio = iniciado(Falsos(tipo=TipoCaso.T3))
    pausa = servicio.reanudar("c", {"decision": "reclasificado", "tipo_corregido": "T4"}).pausa
    assert pausa["dictamen"]["tipo"] == "T4" and pausa["dictamen"]["motivo_verificacion"] == "finiquito"
