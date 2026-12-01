"""Prueba de humo de la interfaz con AppTest: un caso de demostración de punta a punta, sin LLM."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from validacion import agentes_demo

APP = str(Path(__file__).resolve().parents[1] / "src" / "validacion" / "app_streamlit.py")


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("AGENTES", "demo")
    monkeypatch.setenv("UI_BACKEND", "local")  # el grafo en el proceso de la prueba, sin API
    # Vacías (no ausentes): así python-dotenv no carga las claves del .env local y no se llama al modelo.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert not at.exception
    return at


def _por_clave(elementos, prefijo, sufijo=""):
    return next(e for e in elementos if e.key and e.key.startswith(prefijo) and e.key.endswith(sufijo))


def test_pantalla_de_ingreso_con_aviso_de_confidencialidad_y_modo_demo(app):
    assert any("Solo datos sintéticos" in e.value for e in app.error)
    assert app.selectbox(key="modo").value == "demo" and app.selectbox(key="modo").disabled
    assert any("captura manual" in i.value for i in app.sidebar.info)  # sin clave: formulario a mano


def test_caso_de_demostracion_de_punta_a_punta(app):
    nombre, nit = agentes_demo.CLIENTES_DEMO[0]  # pago registrado → T2
    app.text_area(key="correo").input(f"Favor validar a {nombre}, NIT {nit}.").run()
    app.text_area(key="mensaje").input("Solicitud denegada. Cliente registrado en Lista Gris.").run()
    app.button(key="procesar").click().run()
    assert not app.exception
    assert any("#0" in s.value for s in app.subheader)

    # Sin LLM, la analista llena el formulario de la interrupción #0.
    _por_clave(app.text_input, "f-", "-primer_nombre").input("ANDREA").run()
    _por_clave(app.text_input, "f-", "-primer_apellido").input("MORALES").run()
    _por_clave(app.text_input, "f-", "-nit").input(nit).run()
    _por_clave(app.button, "confirmar-").click().run()
    assert not app.exception
    assert any("T2" in s.value for s in app.subheader)
    assert any("Se enviará como: aprobado" in i.value for i in app.info)

    _por_clave(app.button, "aprobar-").click().run()
    assert not app.exception
    assert any("terminado" in h.value for h in app.header)
    assert app.metric[0].value == "T2"


def test_carga_de_la_captura_por_la_interfaz(app, tmp_path):
    """El archivo subido se valida, se guarda fuera del estado y se ve en la #0 (sin LLM: cae al texto)."""
    ejemplos = Path(APP).parents[2] / "datos" / "ejemplos"
    nombre, nit = agentes_demo.CLIENTES_DEMO[0]
    app.text_area(key="correo").input(f"Favor validar a {nombre}, NIT {nit}.").run()
    app.text_area(key="mensaje").input("Solicitud denegada. Cliente registrado en Lista Gris.").run()
    imagen = (ejemplos / "captura_lista_gris.png").read_bytes()
    app.file_uploader(key="captura").set_value(("captura.png", imagen, "image/png")).run()
    app.button(key="procesar").click().run()
    assert not app.exception
    guardadas = list((tmp_path / "estado" / "capturas").rglob("*.png"))
    assert len(guardadas) == 1  # guardada como <sha256>.png
    assert any("no está disponible" in w.value for w in app.warning)  # sin clave: se usa el texto pegado
    assert any(t.key.startswith("den-") and "texto_denegacion" in t.label for t in app.text_area if t.key)


def test_archivo_que_no_es_imagen_se_rechaza(app):
    app.text_area(key="correo").input("Favor validar a alguien, NIT 5832107-1.").run()
    app.file_uploader(key="captura").set_value(("captura.png", b"no soy una imagen", "image/png")).run()
    app.button(key="procesar").click().run()
    assert any("no es una imagen válida" in e.value for e in app.error)
