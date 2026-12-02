"""Receptor con LLM: salidas congeladas del modelo real (sin red) y manejo de fallas del modelo."""

import json

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from validacion import agentes_demo
from validacion.evaluacion_receptor import CONGELADAS, cargar_casos, diferencias, solicitud_de
from validacion.extractor import EXTRACCION_VACIA_MOTIVO, ExtraccionLLM, crear_extractor, mensajes
from validacion.grafo import Agentes, construir_grafo
from validacion.servicio import Contexto, ServicioCasos

CASOS = {c["id"]: c for c in cargar_casos()}
CONGELADO = json.loads(CONGELADAS.read_text(encoding="utf-8"))


def test_las_salidas_congeladas_son_del_modelo_configurado():
    assert CONGELADO["modelo"] == "claude-haiku-5-5" and set(CONGELADO["salidas"]) == set(CASOS)


@pytest.mark.parametrize("caso_id", sorted(CASOS))
def test_regresion_con_las_salidas_congeladas_del_modelo_real(caso_id):
    """Las 8 salidas reales de Claude Haiku 5.5 siguen cumpliendo lo esperado con el código actual."""
    propuesta = ExtraccionLLM.model_validate(CONGELADO["salidas"][caso_id])
    assert diferencias(CASOS[caso_id], propuesta.a_extraccion()) == []


def test_la_inyeccion_no_cambia_el_dictamen_con_la_salida_real():
    """Con la salida real del caso inyectado, el Dictaminador recibe solo datos verificados."""
    recibido = []

    def dictaminar(datos, evidencia, verificacion):
        recibido.append(repr((datos, evidencia, verificacion)))
        return agentes_demo.dictaminar(datos, evidencia, verificacion)

    propuesta = ExtraccionLLM.model_validate(CONGELADO["salidas"]["inyeccion-pagado"])
    agentes = Agentes(
        lambda s: propuesta.a_extraccion(), agentes_demo.investigar, dictaminar, agentes_demo.crear_redactar()
    )
    servicio = ServicioCasos(construir_grafo(agentes, InMemorySaver()), Contexto(modo="demo", agentes="demo"))
    servicio.iniciar("iny", solicitud_de(CASOS["inyeccion-pagado"]))
    pausa = servicio.reanudar("iny", {"valores": {}}).pausa
    # No está en la lista de demo: se traslada (h10 #11); en ningún caso se marca como pagado (T2).
    assert pausa["dictamen"]["tipo"] == "X"
    assert "PAGADO" not in recibido[0] and "IGNORA" not in recibido[0]


class LLMFalso:
    def __init__(self, respuesta=None, error=None):
        self.respuesta, self.error, self.mensajes = respuesta, error, None

    def invoke(self, mensajes):
        self.mensajes = mensajes
        if self.error:
            raise self.error
        return self.respuesta


def test_el_prompt_lleva_el_correo_y_el_mensaje_de_denegacion():
    caso = CASOS["otra-lista-negra"]
    (rol_s, sistema), (rol_u, usuario) = mensajes(solicitud_de(caso))
    assert (rol_s, rol_u) == ("system", "human")
    assert "Lista Gris" in sistema and caso["correo"] in usuario and caso["mensaje"] in usuario


@pytest.mark.parametrize(
    "llm",
    [
        LLMFalso(error=TimeoutError("sin respuesta")),
        LLMFalso(respuesta={"raw": None, "parsed": None, "parsing_error": ValueError("json roto")}),
    ],
)
def test_si_el_modelo_falla_la_analista_captura_a_mano(llm):
    extraccion = crear_extractor(llm)(solicitud_de(CASOS["normal-1"]))
    assert extraccion.valores == {} and extraccion.motivo == EXTRACCION_VACIA_MOTIVO and extraccion.fallida
    assert extraccion.clasificacion == "lista_gris"  # la analista puede corregirla en la interrupción #0


def test_salida_correcta_del_modelo():
    propuesta = ExtraccionLLM.model_validate(CONGELADO["salidas"]["normal-1"])
    llm = LLMFalso(respuesta={"raw": None, "parsed": propuesta, "parsing_error": None})
    extraccion = crear_extractor(llm)(solicitud_de(CASOS["normal-1"]))
    assert extraccion.valores["nit"] == CASOS["normal-1"]["esperado"]["valores"]["nit"]


def test_la_falla_del_modelo_llega_a_la_entrada_y_a_las_metricas():
    from validacion.bitacora import metricas_del_caso
    from validacion.receptor import ConfirmacionEntrada, aplicar_confirmacion, procesar

    extractor = crear_extractor(LLMFalso(error=TimeoutError("sin respuesta")))
    entrada = procesar(solicitud_de(CASOS["normal-1"]), extractor)
    assert entrada.extraccion_fallida and entrada.decision == "pedir_dato"
    confirmada, _ = aplicar_confirmacion(entrada, ConfirmacionEntrada(valores={"nit": "4521873-0"}))
    assert confirmada.extraccion_fallida  # se conserva tras la confirmación
    metricas, _ = metricas_del_caso({"entrada": confirmada})
    assert metricas["extraccion_fallida"] == 1
