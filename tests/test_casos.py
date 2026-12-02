"""Contrato de ``Casos`` (D26): el mismo recorrido contra el servicio local y contra el cliente HTTP.

Agentes de demostración, sin LLM (la analista llena la #0) y sin MLflow.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from validacion import agentes_demo
from validacion.api.app import crear_app
from validacion.esquemas import Borrador, Finiquito, TipoCaso, dictamen_vigente
from validacion.ui.casos import (
    BitacoraApagada,
    CasoExistente,
    CasoInexistente,
    ClienteAPI,
    EntradaInvalida,
    PantallaVieja,
    ServicioLocal,
    SinPausa,
    crear_backend,
    estado_tipado,
)
from validacion.ui.logica import armar_revision
from validacion.ui.recursos import crear_recursos
from validacion.vision import MAX_BYTES, CapturaGrande, CapturaInvalida, preparar_imagen

# El TestClient avisa que ignora el timeout por petición; con la API real sí se usa.
pytestmark = pytest.mark.filterwarnings("ignore:You should not use the 'timeout' argument")

EJEMPLOS = Path(__file__).resolve().parents[1] / "datos" / "ejemplos"
MENSAJE = "Solicitud denegada. Cliente registrado en Lista Gris."


def _correo(indice: int, nit: str | None = None) -> tuple[str, str]:
    nombre, nit_real = agentes_demo.CLIENTES_DEMO[indice]
    nit = nit or nit_real
    return f"Favor validar a {nombre}, NIT {nit}.", nit


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    return tmp_path / "estado"


@pytest.fixture(params=["local", "api"])
def casos(request, entorno):
    local = ServicioLocal(crear_recursos(entorno, "demo"), str(entorno), canal="ui")
    if request.param == "local":
        yield local
        return
    app = crear_app(local.recursos, api_key="clave", directorio_estado=str(entorno))
    with TestClient(app) as http:
        yield ClienteAPI("http://testserver", "clave", http=http)


def _confirmar(casos, caso_id, nit, nombre=("ANDREA", "MORALES")):
    id_, _ = casos.interrupcion_pendiente(caso_id)
    valores = {"primer_nombre": nombre[0], "primer_apellido": nombre[1], "nit": nit}
    return casos.reanudar(caso_id, id_, {"valores": valores}, 20)


def _aprobar(casos, caso_id):
    id_, carga = casos.interrupcion_pendiente(caso_id)
    return casos.reanudar(caso_id, id_, armar_revision(carga["borradores"], {}, "aprobar"), 30)


def test_componentes(casos):
    c = casos.componentes()
    assert c.agentes == "demo" and c.llm.con_clave is False and c.checkpointer == "ok"


def test_t2_con_captura_de_punta_a_punta(casos):
    correo, nit = _correo(0)
    imagen = (EJEMPLOS / "captura_lista_gris.png").read_bytes()
    paso = casos.iniciar("K-1", correo, MENSAJE, imagen, None, "operacion", "analista", 12)
    assert paso.interrupcion.pantalla == "#0"
    assert casos.captura("K-1") == preparar_imagen(imagen)

    paso = _confirmar(casos, "K-1", nit)
    assert paso.interrupcion.carga["dictamen"]["tipo"] == "T2"
    paso = _aprobar(casos, "K-1")
    assert paso.estado == "terminado" and paso.interrupcion is None

    [resumen] = casos.casos()
    assert (resumen.caso_id, resumen.estado, resumen.tipo_final, resumen.tipo_espera) == (
        "K-1",
        "terminado",
        "T2",
        None,
    )
    estado = casos.estado("K-1")  # tipado: mismos modelos que el grafo
    assert dictamen_vigente(estado).tipo is TipoCaso.T2
    assert isinstance(estado["borradores"][0], Borrador)
    assert estado["contexto"]["modo"] == "demo" and estado["contexto"]["operador"] == "analista"
    assert [t.interrupcion for t in estado["tiempos"]] == ["ingreso", "confirmar_entrada", "revision"]


def test_pendiente_en_el_resumen(casos):
    casos.iniciar("K-1", _correo(0)[0], MENSAJE)
    [resumen] = casos.casos()
    assert (resumen.estado, resumen.esperando, resumen.tipo_espera) == ("abierto", "#0", "confirmar_entrada")


def test_respuesta_invalida_vuelve_con_error_y_pantalla_vieja_se_rechaza(casos):
    correo, nit = _correo(0)
    casos.iniciar("K-1", correo, MENSAJE)
    id_0, _ = casos.interrupcion_pendiente("K-1")
    _confirmar(casos, "K-1", nit)
    with pytest.raises(PantallaVieja):
        casos.reanudar("K-1", id_0, {"valores": {}})
    id_1, _ = casos.interrupcion_pendiente("K-1")
    paso = casos.reanudar("K-1", id_1, {"decision": "enviar_ya"})
    assert paso.interrupcion.pantalla == "#1" and paso.interrupcion.carga["error"]
    assert paso.interrupcion.id != id_1


def test_t4_con_finiquito_y_verificacion(casos):
    correo, nit = _correo(2)
    finiquito = Finiquito(fecha_emision=date(2026, 1, 10), fecha_cancelacion=date(2026, 1, 5))
    casos.iniciar("K-4", correo, MENSAJE, None, finiquito)
    assert casos.estado("K-4")["solicitud"].finiquito == finiquito
    _confirmar(casos, "K-4", nit, ("CLAUDIA", "SOTO"))
    paso = _aprobar(casos, "K-4")
    assert paso.interrupcion.pantalla == "#2"
    paso = casos.reanudar("K-4", paso.interrupcion.id, "valido")
    assert paso.interrupcion.carga["dictamen"]["tipo"] == "T5"
    _aprobar(casos, "K-4")
    estado = casos.estado("K-4")
    assert [d.tipo.value for d in estado["dictamenes"]] == ["T4", "T5"]


def test_pagos_parciales_son_t3_con_conteo(casos):
    correo, nit = _correo(3)
    casos.iniciar("K-P", correo, MENSAJE)
    paso = _confirmar(casos, "K-P", nit, ("DIEGO", "PIRIR"))
    carga = paso.interrupcion.carga
    assert carga["dictamen"]["tipo"] == "T3"
    assert "1 deuda pendiente" in carga["borradores"][0]["cuerpo"]


def test_datos_contradictorios_se_escalan_sin_borrador(casos):
    correo, nit = _correo(4)
    casos.iniciar("K-E", correo, MENSAJE)
    paso = _confirmar(casos, "K-E", nit, ("ELENA", "TZUL"))
    carga = paso.interrupcion.carga
    assert carga["dictamen"]["tipo"] == "E" and carga["borradores"] == []
    assert carga["dictamen"]["resumen_escalamiento"]["motivo"].startswith("Datos contradictorios")


def test_nit_invalido_pide_el_dato(casos):
    correo, nit = _correo(1, nit="6419055-9")  # dígito verificador equivocado (el válido es 2)
    casos.iniciar("K-F", correo, MENSAJE)
    paso = _confirmar(casos, "K-F", nit, ("BRYAN", "CHUN"))
    carga = paso.interrupcion.carga
    assert carga["entrada"]["decision"] == "pedir_dato" and carga["entrada"]["nit_valido"] is False
    assert carga.get("dictamen") is None
    [borrador] = carga["borradores"]
    assert borrador["clase"] == "pedido_dato" and "nit" in borrador["cuerpo"]


def test_errores_esperados(casos):
    correo, _ = _correo(0)
    casos.iniciar("K-1", correo, MENSAJE)
    with pytest.raises(CasoExistente):
        casos.iniciar("K-1", correo, MENSAJE)
    with pytest.raises(CasoInexistente):
        casos.estado("NO-EXISTE")
    with pytest.raises(EntradaInvalida):
        casos.iniciar("K-2", "   ", MENSAJE)
    with pytest.raises(CapturaGrande):
        casos.iniciar("K-3", correo, MENSAJE, b"0" * (MAX_BYTES + 1))
    with pytest.raises(CapturaInvalida):
        casos.iniciar("K-3", correo, MENSAJE, b"no soy imagen")
    with pytest.raises(BitacoraApagada):
        casos.registrar_run("K-1")
    assert casos.captura("K-1") is None


def test_caso_terminado_no_acepta_respuestas(casos):
    correo, nit = _correo(0)
    casos.iniciar("K-1", correo, MENSAJE)
    _confirmar(casos, "K-1", nit)
    _aprobar(casos, "K-1")
    with pytest.raises(SinPausa):
        casos.reanudar("K-1", "cualquiera", {"decision": "aprobado"})


def test_estado_tipado_ida_y_vuelta(entorno):
    """El JSON de la API reconstruye exactamente los modelos del estado (menos la ruta de la captura)."""
    local = ServicioLocal(crear_recursos(entorno, "demo"), str(entorno))
    correo, nit = _correo(2)
    imagen = (EJEMPLOS / "captura_lista_gris.png").read_bytes()
    finiquito = Finiquito(fecha_emision=date(2026, 1, 10), fecha_cancelacion=date(2026, 1, 5))
    local.iniciar("K-4", correo, MENSAJE, imagen, finiquito)
    _confirmar(local, "K-4", nit, ("CLAUDIA", "SOTO"))
    _aprobar(local, "K-4")
    original = local.estado("K-4")
    assert estado_tipado(jsonable_encoder(original)) == original


# ------------------------------------------------------------------ selección del backend


def test_backend_api_sin_url_no_arranca(monkeypatch):
    monkeypatch.setenv("UI_BACKEND", "api")
    monkeypatch.setenv("API_URL", "")
    monkeypatch.setenv("API_KEY", "clave")
    with pytest.raises(RuntimeError, match="API_URL"):
        crear_backend()


def test_backend_por_defecto_es_api(monkeypatch):
    monkeypatch.delenv("UI_BACKEND", raising=False)
    monkeypatch.setenv("API_URL", "http://api:8000")
    monkeypatch.setenv("API_KEY", "clave")
    assert isinstance(crear_backend(), ClienteAPI)


def test_backend_desconocido(monkeypatch):
    monkeypatch.setenv("UI_BACKEND", "otro")
    with pytest.raises(RuntimeError, match="UI_BACKEND"):
        crear_backend()


def test_backend_local(monkeypatch, entorno):
    monkeypatch.setenv("UI_BACKEND", "local")
    monkeypatch.setenv("ESTADO_DIR", str(entorno))
    assert isinstance(crear_backend(), ServicioLocal)


def test_api_caida_es_un_error_claro():
    from validacion.ui.casos import ApiNoDisponible

    cliente = ClienteAPI("http://127.0.0.1:9", "clave")  # puerto sin servicio
    with pytest.raises(ApiNoDisponible, match="No se pudo conectar"):
        cliente.casos()
