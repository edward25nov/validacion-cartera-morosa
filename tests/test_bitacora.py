"""Bitácora: métricas del caso (sin MLflow) e integración con MLflow sobre un sqlite temporal."""

from __future__ import annotations

import pytest

from tests.test_grafo import APROBAR, CONFIRMAR, CORREO, Falsos, nuevo
from validacion import bitacora
from validacion.bitacora import Precios, metricas_del_caso, traza
from validacion.esquemas import Solicitud, TipoCaso
from validacion.servicio import Contexto, ServicioCasos


def activar_temporal(tmp_path, experimento: str) -> bool:
    """MLflow sobre un sqlite temporal, con los artefactos también en tmp (no en ./mlruns)."""
    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    return bitacora.activar(uri, experimento, langchain=False, artefactos=tmp_path / "artefactos")


@pytest.fixture(autouse=True)
def _bitacora_apagada():
    bitacora.desactivar()
    yield
    bitacora.desactivar()


def correr_t4(servicio: ServicioCasos, caso: str = "t4"):
    """Caso T4: ingreso 40 s, confirmar 30 s, revisar T4 90 s, verificación 20 s, revisar T5 60 s."""
    assert (
        servicio.iniciar(
            caso,
            Solicitud(
                correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."
            ),
            40,
        ).pausa["tipo"]
        == "confirmar_entrada"
    )
    assert servicio.reanudar(caso, CONFIRMAR, 30).pausa["tipo"] == "revision"
    assert servicio.reanudar(caso, APROBAR, 90).pausa["tipo"] == "verificacion_finiquito"
    assert servicio.reanudar(caso, "valido", 20).pausa["tipo"] == "revision"
    return servicio.reanudar(caso, {"decision": "corregido", "textos_finales": {0: "texto editado"}}, 60)


def test_el_reporte_separa_t4_por_finiquito_y_por_fraude_y_el_origen_del_pedido():
    from validacion.esquemas import Dictamen, ResultadoReceptor

    t4 = Dictamen(tipo=TipoCaso.T4, reglas_aplicadas=["GE-FRAUDE"], justificacion="x (supuesto A del equipo)",
                  motivo_verificacion="fraude")  # fmt: skip
    t3 = Dictamen(
        tipo=TipoCaso.T3, reglas_aplicadas=["V-FRAUDE-PENDIENTE"], justificacion="regla de la analista"
    )
    _, params = metricas_del_caso({"dictamenes": [t4, t3]})
    assert params["historial_tipos"] == "T4→T3" and params["tipo_reporte"] == "T4-fraude→T3"
    assert params["motivo_verificacion"] == "fraude" and params["origen_reglas"] == "analista"
    p = Dictamen(
        tipo=TipoCaso.P,
        reglas_aplicadas=["ID-SIN-DPI-FECHA"],
        justificacion="(supuesto C del equipo)",
        dato_faltante="el DPI",
        supuestos=["C"],
    )
    entrada = ResultadoReceptor(decision="valida")
    _, params = metricas_del_caso({"dictamenes": [p], "entrada": entrada})
    assert params["pedido_datos"] == "dictaminador" and params["origen_reglas"] == "supuesto_equipo"
    _, params = metricas_del_caso({"entrada": ResultadoReceptor(decision="pedir_dato")})
    assert params["pedido_datos"] == "receptor"


def test_traza_no_hace_nada_si_la_bitacora_no_esta_activa():
    @traza("x")
    def doble(n):
        return 2 * n

    assert doble(2) == 4 and not bitacora.activa()


def test_metricas_del_caso_suman_el_tiempo_de_las_tres_interrupciones():
    falsos = Falsos(tipo=TipoCaso.T4)
    servicio = ServicioCasos(nuevo(falsos))
    servicio.iniciar(
        "t4",
        Solicitud(correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."),
        40,
    )
    servicio.reanudar("t4", {"valores": {"segundo_nombre": "Josefa"}}, 30)
    servicio.reanudar("t4", APROBAR, 90)
    servicio.reanudar("t4", "valido", 20)
    paso = servicio.reanudar("t4", {"decision": "corregido", "textos_finales": {0: "texto editado"}}, 60)
    assert paso.pausa is None
    metricas, parametros = metricas_del_caso(servicio.grafo.get_state(servicio._cfg("t4")).values)
    assert metricas["minutos_analista_total"] == pytest.approx(240 / 60)  # incluye la pantalla de ingreso
    assert metricas["minutos_ingreso"] == pytest.approx(40 / 60)
    assert metricas["minutos_confirmacion"] == pytest.approx(0.5)
    assert metricas["minutos_revision_total"] == pytest.approx(150 / 60)  # las dos revisiones
    assert metricas["minutos_verificacion"] == pytest.approx(20 / 60)
    assert metricas["n_revisiones"] == 2 and metricas["n_correcciones_entrada"] == 1
    assert metricas["borradores_revisados"] == 2 and metricas["borradores_editados"] == 1
    assert metricas["borradores_sin_cambios"] == 1
    assert parametros["historial_tipos"] == "T4→T5" and parametros["tipo_final"] == "T5"


def test_respuesta_invalida_suma_su_tiempo():
    servicio = ServicioCasos(nuevo(Falsos()))
    servicio.iniciar(
        "c", Solicitud(correo_original="x", mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris.")
    )
    servicio.reanudar("c", CONFIRMAR, 10)
    assert "error" in servicio.reanudar("c", {"decision": "reclasificado"}, 15).pausa  # inválida
    servicio.reanudar("c", APROBAR, 5)
    metricas, _ = metricas_del_caso(servicio.grafo.get_state(servicio._cfg("c")).values)
    assert metricas["minutos_revision_total"] == pytest.approx(20 / 60)


def test_reanudar_un_caso_que_no_espera_respuesta():
    servicio = ServicioCasos(nuevo(Falsos()))
    with pytest.raises(ValueError, match="no está esperando"):
        servicio.reanudar("inexistente", APROBAR)


def test_precios_sin_modelo_no_inventan_costo(tmp_path):
    ruta = tmp_path / "precios.yaml"
    ruta.write_text(
        "fecha_consulta: 2026-11-25\n"
        "proveedores:\n  anthropic:\n    m:\n"
        "      entrada_usd_por_millon: 1\n      salida_usd_por_millon: 5\n"
    )
    precios = Precios.leer(ruta)
    assert precios.costo("anthropic", "m", 1_000_000, 200_000) == pytest.approx(2.0)
    assert precios.costo("anthropic", "otro", 10, 10) is None
    assert precios.costo("openrouter", "m", 10, 10) is None and precios.costo(None, None, 10, 10) is None


def test_precios_del_repositorio_cubren_los_tres_modelos_en_ambos_proveedores():
    from pathlib import Path

    precios = Precios.leer(Path(__file__).resolve().parents[1] / "configs" / "precios.yaml")
    assert precios.fecha_consulta and set(precios.fuentes) == {"anthropic", "openrouter"}
    for proveedor in ("anthropic", "openrouter"):
        for modelo in ("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"):
            assert precios.costo(proveedor, modelo, 1_000_000, 0) > 0
    # Haiku 5.5: 1000 tokens de entrada y 200 de salida → 0.0001 + 0.0001 USD
    assert precios.costo("anthropic", "claude-haiku-5-5", 1000, 200) == pytest.approx(0.0002)


@pytest.mark.mlflow
def test_integracion_trazas_por_tramo_y_run_por_caso(tmp_path):
    import mlflow

    assert activar_temporal(tmp_path, "prueba-bitacora")
    servicio = ServicioCasos(
        nuevo(Falsos(tipo=TipoCaso.T4)),
        Contexto(modo="evaluacion", operador="equipo", modelo="m", proveedor="anthropic"),
    )
    paso = correr_t4(servicio)
    assert paso.pausa is None and paso.trace_id

    trazas = bitacora.trazas_del_caso("t4")
    tramos = [t.info.tags["tramo"] for t in trazas]
    assert tramos == ["inicio", "confirmacion", "revision", "verificacion", "revision"]
    assert all(t.info.tags["modo"] == "evaluacion" and t.info.tags["operador"] == "equipo" for t in trazas)
    assert all(t.info.tags["proveedor"] == "anthropic" and t.info.tags["modelo"] == "m" for t in trazas)
    assert trazas[2].info.tags["tipo"] == "T4" and trazas[-1].info.tags["tipo"] == "T5"
    assert trazas[-1].info.tags["decision_revision"] == "corregido"
    assert [t.info.tags["estado"] for t in trazas] == ["abierto"] * 4 + ["terminado"]

    # Spans de los nodos (agentes como AGENT) y de las piezas propias; la pausa no es un error.
    nombres = {s.name: s for t in trazas for s in t.data.spans}
    assert {"receptor", "investigador", "dictaminador", "redactor", "verificar_extraccion"} <= set(nombres)
    assert nombres["dictaminador"].span_type == "AGENT"
    errores = [s.name for t in trazas for s in t.data.spans if str(s.status.status_code).endswith("ERROR")]
    assert errores == []

    runs = mlflow.search_runs(
        experiment_ids=[bitacora.experimento_id()],
        filter_string="tags.caso_id = 't4' and tags.modo = 'evaluacion'",
        output_format="list",
    )
    assert len(runs) == 1
    m = runs[0].data.metrics
    assert m["minutos_analista_total"] == pytest.approx(240 / 60)
    assert m["minutos_ingreso"] == pytest.approx(40 / 60)
    assert m["minutos_revision_total"] == pytest.approx(150 / 60)
    assert m["n_tramos"] == 5 and m["latencia_sistema_seg"] > 0
    assert "costo_estimado_usd" not in m  # sin precios registrados no se inventa
    assert runs[0].data.params["historial_tipos"] == "T4→T5"


@pytest.mark.mlflow
def test_integracion_un_caso_abierto_no_tiene_run(tmp_path):
    import mlflow

    activar_temporal(tmp_path, "prueba-abierto")
    servicio = ServicioCasos(nuevo(Falsos(tipo=TipoCaso.T4)))
    servicio.iniciar(
        "abierto",
        Solicitud(correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."),
    )
    servicio.reanudar("abierto", CONFIRMAR, 10)
    servicio.reanudar("abierto", APROBAR, 10)  # queda esperando la verificación del finiquito
    trazas = bitacora.trazas_del_caso("abierto")
    assert trazas[-1].info.tags["estado"] == "abierto"
    assert trazas[-1].info.tags["siguiente"] == "verificacion_finiquito"
    runs = mlflow.search_runs(experiment_ids=[bitacora.experimento_id()], output_format="list")
    assert runs == []


@pytest.mark.mlflow
def test_extracto_de_la_bitacora_en_markdown(tmp_path):
    import importlib.util
    from pathlib import Path

    activar_temporal(tmp_path, "prueba-extracto")
    correr_t4(ServicioCasos(nuevo(Falsos(tipo=TipoCaso.T4)), Contexto(modo="demo")))
    ruta = Path(__file__).resolve().parents[1] / "scripts" / "extracto_bitacora.py"
    spec = importlib.util.spec_from_file_location("extracto_bitacora", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    texto = modulo.generar_extracto("t4")
    assert texto.startswith("# Bitácora del caso `t4`") and "Modo: **demo**" in texto
    assert texto.count("## ") == 5 and "tramo «verificacion»" in texto
    assert "| dictaminador | AGENT |" in texto and "PAUSA" in texto


@pytest.mark.parametrize("caso_id", ["", "a b", "x' or '1'='1", "ñandú", "a" * 65])
def test_caso_id_invalido_se_rechaza(caso_id):
    servicio = ServicioCasos(nuevo(Falsos()))
    with pytest.raises(ValueError, match="caso_id inválido"):
        servicio.iniciar(
            caso_id,
            Solicitud(
                correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."
            ),
        )


@pytest.mark.mlflow
def test_integracion_un_error_del_grafo_deja_traza_encontrable(tmp_path):
    activar_temporal(tmp_path, "prueba-error")
    falsos = Falsos()

    def investigar_roto(datos):
        raise RuntimeError("la fuente no respondió")

    falsos.investigar = investigar_roto
    servicio = ServicioCasos(nuevo(falsos), Contexto(modo="demo"))
    servicio.iniciar(
        "con-error",
        Solicitud(correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."),
    )
    with pytest.raises(RuntimeError, match="no respondió"):
        servicio.reanudar("con-error", CONFIRMAR, 5)
    trazas = bitacora.trazas_del_caso("con-error")
    assert [t.info.tags["tramo"] for t in trazas] == ["inicio", "confirmacion"]
    ultima = trazas[-1].info
    assert ultima.tags["estado"] == "error" and ultima.tags["error"] == "RuntimeError"
    assert ultima.tags["modo"] == "demo" and str(ultima.state).endswith("ERROR")


@pytest.mark.mlflow
def test_integracion_si_mlflow_falla_al_cerrar_el_caso_termina_igual(tmp_path, monkeypatch, caplog):
    import mlflow

    activar_temporal(tmp_path, "prueba-run-fallido")
    servicio = ServicioCasos(nuevo(Falsos(tipo=TipoCaso.T2)))
    servicio.iniciar(
        "cierre",
        Solicitud(correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."),
    )
    servicio.reanudar("cierre", CONFIRMAR, 10)

    real = mlflow.start_run

    def caido(*args, **kwargs):
        raise ConnectionError("servidor de MLflow caído")

    monkeypatch.setattr(mlflow, "start_run", caido)
    paso = servicio.reanudar("cierre", APROBAR, 20)
    assert paso.pausa is None and paso.run_registrado is False  # el caso terminó igual
    assert "reintentar con registrar_run" in caplog.text

    monkeypatch.setattr(mlflow, "start_run", real)  # el servidor volvió
    assert servicio.registrar_run("cierre") is True
    assert servicio.registrar_run("cierre") is False  # idempotente: no duplica
    runs = mlflow.search_runs(
        experiment_ids=[bitacora.experimento_id()],
        filter_string="tags.caso_id = 'cierre'",
        output_format="list",
    )
    assert len(runs) == 1 and runs[0].data.metrics["minutos_analista_total"] == pytest.approx(0.5)
    assert runs[0].data.metrics["n_tramos"] == 3


@pytest.mark.mlflow
def test_integracion_no_se_registra_run_de_un_caso_abierto(tmp_path):
    activar_temporal(tmp_path, "prueba-abierto-run")
    servicio = ServicioCasos(nuevo(Falsos()))
    servicio.iniciar(
        "sigue",
        Solicitud(correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."),
    )
    with pytest.raises(ValueError, match="sigue abierto"):
        servicio.registrar_run("sigue")


def test_contexto_desde_la_configuracion_del_modelo():
    from validacion.modelo import cargar_config

    c = Contexto.desde_config(
        cargar_config({"OPENROUTER_API_KEY": "sk-falsa"}), modo="demo", operador="analista"
    )
    assert (c.modo, c.operador, c.modelo, c.proveedor) == (
        "demo",
        "analista",
        "claude-haiku-5-5",
        "openrouter",
    )


def _extracto():
    import importlib.util
    from pathlib import Path

    ruta = Path(__file__).resolve().parents[1] / "scripts" / "extracto_bitacora.py"
    spec = importlib.util.spec_from_file_location("extracto_bitacora", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.mark.parametrize(
    ("nombre", "tipo", "esperado"),
    [
        ("receptor", "AGENT", True),
        ("verificar_extraccion", "PARSER", True),
        ("buscar_por_nit", "RETRIEVER", True),
        ("verificar_borrador", "TOOL", True),
        ("ChatAnthropic", "CHAT_MODEL", True),
        ("revision", "CHAIN", True),
        ("redactar_con_respaldo", "CHAIN", True),
        ("RunnableSequence", "CHAIN", False),
        ("RunnableParallel<raw>", "CHAIN", False),
        ("PydanticOutputParser", "CHAIN", False),
        ("RunnableLambda", "CHAIN", False),
    ],
)
def test_extracto_resumido_oculta_los_pasos_internos_de_langchain(nombre, tipo, esperado):
    assert _extracto().visible(nombre, tipo) is esperado


def test_contexto_con_git_sha_vacio_cae_a_local(monkeypatch):
    import importlib

    import validacion.servicio as servicio_mod

    monkeypatch.setenv("GIT_SHA", "  ")
    recargado = importlib.reload(servicio_mod)
    try:
        assert recargado.Contexto().version == "local"
    finally:
        monkeypatch.delenv("GIT_SHA")
        importlib.reload(servicio_mod)


def test_agentes_de_demostracion_fuerzan_el_modo_demo():
    from validacion.modelo import cargar_config

    with pytest.raises(ValueError, match="modo debe ser «demo»"):
        Contexto(modo="evaluacion", agentes="demo")
    with pytest.raises(ValueError, match="modo debe ser «demo»"):
        Contexto(modo="operacion", agentes="demo")
    c = Contexto.desde_config(cargar_config({}), modo="evaluacion", agentes="demo")
    assert (c.modo, c.agentes) == ("demo", "demo")
    assert Contexto.desde_config(cargar_config({}), modo="evaluacion").modo == "evaluacion"


@pytest.mark.mlflow
def test_integracion_corridas_demo_llevan_la_etiqueta_agentes(tmp_path):
    import mlflow

    activar_temporal(tmp_path, "prueba-agentes-demo")
    servicio = ServicioCasos(nuevo(Falsos(tipo=TipoCaso.T2)), Contexto(modo="demo", agentes="demo"))
    servicio.iniciar(
        "demo-1",
        Solicitud(correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."),
        5,
    )
    servicio.reanudar("demo-1", CONFIRMAR, 5)
    servicio.reanudar("demo-1", APROBAR, 5)
    assert all(t.info.tags["agentes"] == "demo" for t in bitacora.trazas_del_caso("demo-1"))
    runs = mlflow.search_runs(
        experiment_ids=[bitacora.experimento_id()],
        filter_string="tags.agentes = 'demo' and tags.modo = 'demo'",
        output_format="list",
    )
    assert len(runs) == 1
    reales = mlflow.search_runs(
        experiment_ids=[bitacora.experimento_id()],
        filter_string="tags.agentes = 'real'",
        output_format="list",
    )
    assert reales == []


@pytest.mark.mlflow
def test_integracion_el_contexto_se_fija_al_iniciar_el_caso(tmp_path):
    activar_temporal(tmp_path, "prueba-contexto")
    grafo = nuevo(Falsos(tipo=TipoCaso.T2))
    ServicioCasos(grafo, Contexto(modo="evaluacion", operador="analista")).iniciar(
        "fijo",
        Solicitud(correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."),
    )
    # Otra sesión (días después) con otro modo en la barra lateral retoma el caso.
    otra = ServicioCasos(grafo, Contexto(modo="operacion", operador="equipo"))
    otra.reanudar("fijo", CONFIRMAR)
    otra.reanudar("fijo", APROBAR)
    trazas = bitacora.trazas_del_caso("fijo")
    assert {t.info.tags["modo"] for t in trazas} == {"evaluacion"}
    assert {t.info.tags["operador"] for t in trazas} == {"analista"}
    assert otra.casos() == ["fijo"]


def _spans(caso: str) -> list:
    import mlflow

    mlflow.flush_trace_async_logging()
    return [(traza, s) for traza in bitacora.trazas_del_caso(caso) for s in traza.data.spans]


@pytest.mark.mlflow
def test_integracion_las_pausas_quedan_en_ok_y_marcadas(tmp_path):
    """TracerConPausas: GraphInterrupt no es un error. Ningún span ERROR en un T4 completo, y los spans
    de cada pausa quedan en OK con interrupcion=True y lo que vio la analista como salida."""
    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    bitacora.activar(uri, "prueba-pausas", langchain=True, artefactos=tmp_path / "artefactos")
    correr_t4(ServicioCasos(nuevo(Falsos(tipo=TipoCaso.T4)), Contexto(modo="demo")))
    spans = _spans("t4")
    assert spans and all(traza.info.state == "OK" for traza, _ in spans)
    assert [s.name for _, s in spans if s.status.status_code.value == "ERROR"] == []
    pausas = [s for _, s in spans if (s.attributes or {}).get("interrupcion")]
    # 4 pausas (#0, #1 del T4, #2, #1 del T5) y en cada una el span de LangGraph y el propio del nodo
    assert {s.name for s in pausas} == {"confirmar_entrada", "revision", "espera_verificacion"}
    del_tracer = [s for s in pausas if "pausa" in (s.outputs or {}) and s.span_type == "CHAIN"]
    assert any(p["pausa"][0]["tipo"] == "revision" for p in (s.outputs for s in del_tracer))
    # El extracto resumido y el completo ya no muestran ERROR por las pausas.
    modulo = _extracto()
    assert "| ERROR |" not in modulo.generar_extracto("t4")
    assert "| ERROR |" not in modulo.generar_extracto("t4", completo=True)
    assert "PAUSA" in modulo.generar_extracto("t4")


@pytest.mark.mlflow
def test_integracion_un_error_real_sigue_en_error(tmp_path):
    """Las pausas se tratan aparte; una excepción de verdad deja el span del nodo y la traza en ERROR."""
    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    bitacora.activar(uri, "prueba-error", langchain=True, artefactos=tmp_path / "artefactos")

    class Roto(Falsos):
        def dictaminar(self, datos, evidencia, verificacion):
            raise RuntimeError("fuente caída")

    servicio = ServicioCasos(nuevo(Roto()), Contexto(modo="demo"))
    servicio.iniciar("roto", Solicitud(correo_original=CORREO, mensaje_denegacion="Lista Gris"))
    with pytest.raises(RuntimeError, match="fuente caída"):
        servicio.reanudar("roto", CONFIRMAR)
    trazas = {t.info.tags.get("tramo"): t for t in bitacora.trazas_del_caso("roto")}
    assert trazas["confirmacion"].info.state == "ERROR"
    errores = [s.name for s in trazas["confirmacion"].data.spans if s.status.status_code.value == "ERROR"]
    assert "dictaminador" in errores
    assert trazas["inicio"].info.state == "OK"  # la pausa del inicio no se volvió error


@pytest.mark.mlflow
def test_integracion_la_llamada_al_modelo_queda_bajo_su_nodo(tmp_path):
    """Sin autolog, el tracer por callbacks se propaga a los modelos que se invocan dentro de un nodo."""
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    bitacora.activar(uri, "prueba-modelo", langchain=True, artefactos=tmp_path / "artefactos")
    modelo = FakeListChatModel(responses=["lista_gris"])

    class ConModelo(Falsos):
        def extraer(self, solicitud):
            modelo.invoke("clasifica el correo")
            return super().extraer(solicitud)

    ServicioCasos(nuevo(ConModelo()), Contexto(modo="demo")).iniciar(
        "llm", Solicitud(correo_original=CORREO, mensaje_denegacion="Lista Gris")
    )
    [traza] = bitacora.trazas_del_caso("llm")
    por_id = {s.span_id: s for s in traza.data.spans}
    [chat] = [s for s in traza.data.spans if s.span_type == "CHAT_MODEL"]
    ancestros = []
    padre = por_id.get(chat.parent_id)
    while padre is not None:
        ancestros.append(padre.name)
        padre = por_id.get(padre.parent_id)
    assert "receptor" in ancestros and ancestros[-1] == "caso llm · inicio"
    nombres = [s.name for s in traza.data.spans]
    assert nombres.count("LangGraph") == 1  # sin autolog: ningún span duplicado del grafo


def test_sin_bitacora_no_hay_callbacks():
    assert bitacora.callbacks() == []


@pytest.mark.mlflow
@pytest.mark.parametrize(("modo", "se_guarda"), [("demo", True), ("evaluacion", True), ("operacion", False)])
def test_integracion_la_captura_va_a_mlflow_solo_fuera_de_operacion(tmp_path, modo, se_guarda):
    import io

    import mlflow
    from PIL import Image

    from validacion.vision import guardar_captura

    activar_temporal(tmp_path, f"prueba-captura-{modo}")
    buffer = io.BytesIO()
    Image.new("RGB", (50, 20), "white").save(buffer, format="PNG")
    ruta, huella = guardar_captura(tmp_path / "estado", "cap", buffer.getvalue())
    servicio = ServicioCasos(nuevo(Falsos(tipo=TipoCaso.T2)), Contexto(modo=modo))
    solicitud = Solicitud(
        correo_original=CORREO, mensaje_denegacion="Lista Gris", captura_ruta=ruta, captura_sha256=huella
    )
    servicio.iniciar("cap", solicitud)
    servicio.reanudar("cap", CONFIRMAR)
    servicio.reanudar("cap", APROBAR)
    run = mlflow.search_runs(experiment_ids=[bitacora.experimento_id()], output_format="list")[0]
    artefactos = [a.path for a in mlflow.MlflowClient().list_artifacts(run.info.run_id, "captura")]
    assert bool(artefactos) is se_guarda
