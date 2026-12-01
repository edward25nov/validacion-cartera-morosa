"""API HTTP (D26) con TestClient: agentes de demostración, sin LLM y sin MLflow."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from validacion import agentes_demo
from validacion.api.app import CLAVE_EJEMPLO, MAX_CUERPO, crear_app
from validacion.servicio import Contexto, ServicioCasos
from validacion.ui.logica import armar_revision
from validacion.ui.recursos import crear_recursos
from validacion.vision import MAX_BYTES, preparar_imagen

RAIZ = Path(__file__).resolve().parents[1]
EJEMPLOS = RAIZ / "datos" / "ejemplos"
CLAVE = "clave-de-prueba"
ENCABEZADOS = {"X-API-Key": CLAVE}
NOMBRE, NIT = agentes_demo.CLIENTES_DEMO[0]  # pago registrado → T2
CORREO = f"Favor validar a {NOMBRE}, NIT {NIT}."
MENSAJE = "Solicitud denegada. Cliente registrado en Lista Gris."


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    # Vacías (no ausentes): así python-dotenv no carga las claves del .env local y no se llama al modelo.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    return tmp_path / "estado"


@pytest.fixture
def api(entorno):
    app = crear_app(crear_recursos(entorno, "demo"), api_key=CLAVE, directorio_estado=str(entorno))
    with TestClient(app) as cliente:
        cliente.headers.update(ENCABEZADOS)
        yield cliente


def _iniciar(api, caso_id="API-1", **campos):
    datos = {"caso_id": caso_id, "correo": CORREO, "mensaje_denegacion": MENSAJE, **campos}
    return api.post("/casos", data=datos)


def _reanudar(api, caso_id, interrupcion_id, respuesta, **extra):
    cuerpo = {"interrupcion_id": interrupcion_id, "respuesta": respuesta, **extra}
    return api.post(f"/casos/{caso_id}/reanudar", json=cuerpo)


def _confirmar(api, caso_id, paso):
    # Sin LLM, la analista llena el formulario de la #0 (igual que en la interfaz).
    valores = {"primer_nombre": "ANDREA", "primer_apellido": "MORALES", "nit": NIT}
    return _reanudar(api, caso_id, paso["interrupcion"]["id"], {"valores": valores}, segundos_pantalla=30)


# ------------------------------------------------------------------ arranque y salud


def test_sin_api_key_no_arranca(entorno, monkeypatch):
    recursos = crear_recursos(entorno, "demo")
    # Vacía (no ausente): así python-dotenv no la toma del .env local.
    monkeypatch.setenv("API_KEY", "")
    with pytest.raises(RuntimeError, match="API_KEY"):
        crear_app(recursos, directorio_estado=str(entorno))
    with pytest.raises(RuntimeError, match="API_KEY"):
        crear_app(recursos, api_key="  ", directorio_estado=str(entorno))


def test_la_clave_sale_del_entorno(entorno, monkeypatch):
    monkeypatch.setenv("API_KEY", "desde-el-entorno")
    app = crear_app(crear_recursos(entorno, "demo"), directorio_estado=str(entorno))
    with TestClient(app) as cliente:
        assert cliente.get("/casos", headers={"X-API-Key": "desde-el-entorno"}).status_code == 200


def test_salud_sin_clave_solo_dice_ok(api):
    r = api.get("/salud", headers={"X-API-Key": ""})
    assert r.status_code == 200 and r.json() == {"estado": "ok"}


def test_salud_detalle_pide_clave_y_no_expone_secretos_ni_rutas(api, entorno):
    assert api.get("/salud/detalle", headers={"X-API-Key": "otra"}).status_code == 401
    r = api.get("/salud/detalle")
    assert r.status_code == 200
    detalle = r.json()
    assert detalle["checkpointer"] == "ok" and detalle["mlflow"] == "apagada"
    assert detalle["agentes"] == "demo" and detalle["llm"]["con_clave"] is False
    assert detalle["clave_api_de_ejemplo"] is False
    assert CLAVE not in r.text and str(entorno) not in r.text


def test_clave_de_ejemplo_arranca_pero_avisa(entorno, caplog):
    app = crear_app(crear_recursos(entorno, "demo"), api_key=CLAVE_EJEMPLO, directorio_estado=str(entorno))
    assert "clave de ejemplo" in caplog.text
    with TestClient(app) as cliente:
        r = cliente.get("/salud/detalle", headers={"X-API-Key": CLAVE_EJEMPLO})
    assert r.json()["clave_api_de_ejemplo"] is True


@pytest.mark.parametrize(
    ("metodo", "ruta"),
    [
        ("get", "/casos"),
        ("post", "/casos"),
        ("get", "/casos/X"),
        ("post", "/casos/X/reanudar"),
        ("get", "/casos/X/captura"),
    ],
)
def test_todo_pide_clave(api, metodo, ruta):
    r = getattr(api, metodo)(ruta, headers={"X-API-Key": "incorrecta"})
    assert r.status_code == 401


# ------------------------------------------------------------------ recorrido


def test_caso_de_punta_a_punta_por_la_api(api):
    r = _iniciar(api, segundos_pantalla=12)
    assert r.status_code == 201
    paso = r.json()
    assert paso["estado"] == "abierto" and paso["interrupcion"]["pantalla"] == "#0"
    assert paso["interrupcion"]["carga"]["correo"] == CORREO

    paso = _confirmar(api, "API-1", paso).json()
    assert paso["interrupcion"]["pantalla"] == "#1"
    carga = paso["interrupcion"]["carga"]
    assert carga["dictamen"]["tipo"] == "T2"

    respuesta = armar_revision(carga["borradores"], {}, "aprobar")
    paso = _reanudar(api, "API-1", paso["interrupcion"]["id"], respuesta).json()
    assert paso["estado"] == "terminado" and paso["interrupcion"] is None

    casos = api.get("/casos").json()
    assert casos == [
        {
            "caso_id": "API-1",
            "estado": "terminado",
            "esperando": None,
            "tipo_espera": None,
            "tipo_final": "T2",
        }
    ]
    detalle = api.get("/casos/API-1").json()
    assert detalle["estado"] == "terminado" and detalle["tiene_captura"] is False
    assert [t["interrupcion"] for t in detalle["valores"]["tiempos"]] == [
        "ingreso",
        "confirmar_entrada",
        "revision",
    ]


def test_identificador_sugerido_si_no_se_manda(api):
    r = api.post("/casos", data={"correo": CORREO, "mensaje_denegacion": MENSAJE})
    assert r.status_code == 201 and r.json()["caso_id"].startswith("C-")


def test_respuesta_invalida_regresa_la_misma_pantalla_con_error(api):
    paso = _confirmar(api, "API-1", _iniciar(api).json()).json()
    r = _reanudar(api, "API-1", paso["interrupcion"]["id"], {"decision": "enviar_ya"})
    assert r.status_code == 200
    nueva = r.json()["interrupcion"]
    assert nueva["pantalla"] == "#1" and nueva["carga"]["error"]
    assert nueva["id"] != paso["interrupcion"]["id"]  # cada reenvío es una interrupción nueva


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"interrupcion_id": "x"},  # falta la respuesta
        {"respuesta": {"valores": {}}},  # falta el id
        {"interrupcion_id": "x", "respuesta": 5},  # tipo equivocado
        {"interrupcion_id": "x", "respuesta": "valido", "segundos_pantalla": -1},
        {"interrupcion_id": "x", "respuesta": "valido", "otro": 1},  # campo de más
    ],
)
def test_sobre_mal_formado_es_422(api, cuerpo):
    _iniciar(api)
    assert api.post("/casos/API-1/reanudar", json=cuerpo).status_code == 422


def test_respuesta_a_una_pantalla_vieja_es_409(api):
    primera = _iniciar(api).json()
    _confirmar(api, "API-1", primera)
    r = _confirmar(api, "API-1", primera)  # mismo id de la #0, que ya se respondió
    assert r.status_code == 409 and "cambió" in r.json()["detail"]


def test_caso_terminado_no_acepta_respuestas(api):
    paso = _confirmar(api, "API-1", _iniciar(api).json()).json()
    carga = paso["interrupcion"]["carga"]
    _reanudar(api, "API-1", paso["interrupcion"]["id"], armar_revision(carga["borradores"], {}, "aprobar"))
    r = _reanudar(api, "API-1", "cualquiera", {"decision": "aprobado"})
    assert r.status_code == 409 and "no está esperando" in r.json()["detail"]


def test_caso_inexistente_es_404(api):
    assert api.get("/casos/NO-EXISTE").status_code == 404
    assert _reanudar(api, "NO-EXISTE", "x", "valido").status_code == 404
    assert api.get("/casos/NO-EXISTE/captura").status_code == 404


def test_identificador_invalido_o_repetido(api):
    assert _iniciar(api, caso_id="con espacios").status_code == 422
    assert api.get("/casos/con%20espacios").status_code == 422
    assert _iniciar(api).status_code == 201
    r = _iniciar(api)
    assert r.status_code == 409 and "Ya existe" in r.json()["detail"]


def test_campos_del_ingreso(api):
    assert _iniciar(api, correo="   ").status_code == 422
    assert _iniciar(api, correo="x" * 20_001).status_code == 422
    assert _iniciar(api, finiquito_emision="2026-01-10").status_code == 422  # falta la cancelación
    assert _iniciar(api, modo="otro").status_code == 422
    r = _iniciar(api, finiquito_emision="2026-01-10", finiquito_cancelacion="2026-01-05")
    assert r.status_code == 201
    finiquito = api.get("/casos/API-1").json()["valores"]["solicitud"]["finiquito"]
    assert finiquito == {"fecha_emision": "2026-01-10", "fecha_cancelacion": "2026-01-05"}


def test_con_agentes_de_demostracion_el_modo_queda_en_demo(api):
    _iniciar(api, modo="operacion", operador="analista")
    contexto = api.get("/casos/API-1").json()["valores"]["contexto"]
    assert contexto["modo"] == "demo" and contexto["operador"] == "analista"


# ------------------------------------------------------------------ captura


def test_captura_se_guarda_y_se_sirve_sin_exponer_la_ruta(api, entorno):
    imagen = (EJEMPLOS / "captura_lista_gris.png").read_bytes()
    r = api.post(
        "/casos",
        data={"caso_id": "API-1", "correo": CORREO},
        files={"captura": ("captura.png", imagen, "image/png")},
    )
    assert r.status_code == 201
    detalle = api.get("/casos/API-1")
    assert detalle.json()["tiene_captura"] is True
    assert "captura_ruta" not in detalle.json()["valores"]["solicitud"]
    assert str(entorno) not in detalle.text
    servida = api.get("/casos/API-1/captura")
    assert servida.status_code == 200 and servida.headers["content-type"] == "image/png"
    assert servida.content == preparar_imagen(imagen)


def test_captura_alterada_no_se_sirve(api, entorno):
    imagen = (EJEMPLOS / "captura_lista_gris.png").read_bytes()
    api.post("/casos", data={"caso_id": "API-1", "correo": CORREO}, files={"captura": ("c.png", imagen)})
    guardada = next((entorno / "capturas" / "API-1").glob("*.png"))
    guardada.write_bytes(b"otra cosa")
    assert api.get("/casos/API-1/captura").status_code == 409


def test_captura_que_no_es_imagen_es_415(api):
    r = api.post(
        "/casos", data={"correo": CORREO}, files={"captura": ("c.png", b"no soy imagen", "image/png")}
    )
    assert r.status_code == 415


def test_captura_de_mas_de_5_mb_es_413(api):
    r = api.post("/casos", data={"correo": CORREO}, files={"captura": ("c.png", b"0" * (MAX_BYTES + 1))})
    assert r.status_code == 413


def test_peticion_de_mas_de_6_mb_es_413_sin_leerla(api):
    r = api.post("/casos", data={"correo": CORREO}, files={"captura": ("c.png", b"0" * (MAX_CUERPO + 1))})
    assert r.status_code == 413 and "6 MB" in r.json()["detail"]


# ------------------------------------------------------------------ concurrencia y bitácora


def test_los_candados_por_caso_no_se_acumulan(api):
    _confirmar(api, "API-1", _iniciar(api).json())
    _iniciar(api, caso_id="API-2")
    assert len(api.app.state.candados) == 0


def test_canal_va_en_las_etiquetas_del_tramo(entorno):
    recursos = crear_recursos(entorno, "demo")
    contexto = Contexto.desde_config(recursos.config, agentes="demo")
    servicio = ServicioCasos(recursos.grafo, contexto, canal="ui")
    from validacion.esquemas import Solicitud

    servicio.iniciar("C-1", Solicitud(correo_original=CORREO, mensaje_denegacion=MENSAJE))
    etiquetas = servicio._etiquetas("C-1", "inicio", servicio.pausa_pendiente("C-1"), 0.0, 0.1)
    assert etiquetas["canal"] == "ui"
    sin_canal = ServicioCasos(recursos.grafo, contexto)._etiquetas("C-1", "inicio", None, 0.0, 0.1)
    assert "canal" not in sin_canal


def test_canal_invalido_es_422(api):
    assert api.get("/casos", headers={"X-Canal": "otro"}).status_code == 422


# ------------------------------------------------------------------ documentación y compose


def test_openapi_documenta_los_endpoints_la_clave_y_los_dos_errores(api):
    esquema = api.get("/openapi.json").json()
    assert set(esquema["paths"]) == {
        "/salud",
        "/salud/detalle",
        "/casos",
        "/casos/{caso_id}",
        "/casos/{caso_id}/reanudar",
        "/casos/{caso_id}/captura",
        "/casos/{caso_id}/registrar-run",
    }
    assert "APIKeyHeader" in esquema["components"]["securitySchemes"]
    reanudar = esquema["paths"]["/casos/{caso_id}/reanudar"]["post"]
    assert {"200", "409", "422"} <= set(reanudar["responses"])
    ejemplos = reanudar["requestBody"]["content"]["application/json"]["examples"]
    assert {"confirmar", "aprobar", "verificacion", "invalida"} <= set(ejemplos)
    assert api.get("/docs").status_code == 200
