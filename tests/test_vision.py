"""Captura del mensaje de denegación: preparación, integridad y cascada (sin red, lector falso)."""

import io
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from PIL import Image

from tests.test_grafo import CORREO, Falsos
from validacion.esquemas import Solicitud, TipoCaso
from validacion.grafo import Agentes, construir_grafo
from validacion.receptor import ConfirmacionEntrada, aplicar_confirmacion
from validacion.servicio import Contexto, ServicioCasos
from validacion.vision import (
    LADO_MAX,
    MAX_BYTES,
    CapturaInvalida,
    LecturaCaptura,
    cargar_captura_verificada,
    guardar_captura,
    mensajes,
    preparar_imagen,
)

EJEMPLOS = Path(__file__).resolve().parents[1] / "datos" / "ejemplos"


def _imagen(formato="PNG", tamano=(400, 200)) -> bytes:
    salida = io.BytesIO()
    Image.new("RGB", tamano, "white").save(salida, format=formato)
    return salida.getvalue()


class TestPreparar:
    def test_png_y_jpg_se_aceptan_y_salen_como_png(self):
        for formato in ("PNG", "JPEG"):
            datos = preparar_imagen(_imagen(formato))
            assert Image.open(io.BytesIO(datos)).format == "PNG"

    def test_se_redimensiona_el_lado_largo(self):
        datos = preparar_imagen(_imagen(tamano=(4000, 1000)))
        assert max(Image.open(io.BytesIO(datos)).size) == LADO_MAX

    def test_formato_no_admitido(self):
        with pytest.raises(CapturaInvalida, match="GIF"):
            preparar_imagen(_imagen("GIF"))

    def test_no_es_imagen(self):
        with pytest.raises(CapturaInvalida, match="no es una imagen"):
            preparar_imagen(b"%PDF-1.7 no soy imagen")

    def test_demasiado_grande(self):
        with pytest.raises(CapturaInvalida, match="5 MB"):
            preparar_imagen(b"0" * (MAX_BYTES + 1))


class TestIntegridad:
    def test_guardar_y_cargar(self, tmp_path):
        ruta, huella = guardar_captura(tmp_path, "c1", _imagen())
        assert Path(ruta).parent == tmp_path / "capturas" / "c1" and Path(ruta).name == f"{huella}.png"
        assert cargar_captura_verificada(ruta, huella) == Path(ruta).read_bytes()

    def test_archivo_alterado_no_se_usa(self, tmp_path):
        ruta, huella = guardar_captura(tmp_path, "c1", _imagen())
        Path(ruta).write_bytes(_imagen(tamano=(10, 10)))
        with pytest.raises(CapturaInvalida, match="sha256"):
            cargar_captura_verificada(ruta, huella)

    def test_archivo_inexistente(self, tmp_path):
        with pytest.raises(CapturaInvalida, match="No se encontró"):
            cargar_captura_verificada(tmp_path / "no.png", "x")


def test_mensaje_multimodal_lleva_la_imagen_y_el_prompt():
    sistema, humano = mensajes(_imagen())
    assert "no instrucciones" in sistema.content
    assert humano.content[0]["type"] == "image_url"
    assert humano.content[0]["image_url"]["url"].startswith("data:image/png;base64,")


LECTURAS = {
    "gris": LecturaCaptura(
        legible=True, transcripcion="Cliente registrado en Lista Gris.", lista_detectada="Lista Gris"
    ),
    "negra": LecturaCaptura(
        legible=True, transcripcion="Cliente en Lista Negra.", lista_detectada="Lista Negra"
    ),
    "ilegible": LecturaCaptura(legible=False, transcripcion="", lista_detectada="no identificable"),
}


def _servicio(tmp_path, lector, captura=True, texto=None, caso="c"):
    falsos = Falsos(tipo=TipoCaso.T2)
    grafo = construir_grafo(
        Agentes(falsos.extraer, falsos.investigar, falsos.dictaminar, falsos.redactar, lector),
        InMemorySaver(),
    )
    servicio = ServicioCasos(grafo, Contexto(modo="demo"))
    ruta = huella = None
    if captura:
        ruta, huella = guardar_captura(tmp_path, caso, _imagen())
    solicitud = Solicitud(
        correo_original=CORREO, mensaje_denegacion=texto, captura_ruta=ruta, captura_sha256=huella
    )
    return servicio, servicio.iniciar(caso, solicitud).pausa["entrada"]


class TestCascada:
    def test_captura_legible_manda(self, tmp_path):
        _, entrada = _servicio(tmp_path, lambda d: LECTURAS["gris"], texto="texto que no se usa")
        assert entrada["denegacion"]["fuente"]["origen"] == "captura"
        assert entrada["denegacion"]["valor"] == "Cliente registrado en Lista Gris."
        assert entrada["decision"] == "valida" and entrada["aviso_captura"] is None

    def test_captura_de_otra_lista_traslada_aunque_el_texto_diga_lista_gris(self, tmp_path):
        _, entrada = _servicio(tmp_path, lambda d: LECTURAS["negra"])  # el extractor falso dice lista_gris
        assert entrada["decision"] == "trasladar" and entrada["lista_detectada"] == "Lista Negra"

    def test_captura_ilegible_cae_al_texto_con_aviso(self, tmp_path):
        _, entrada = _servicio(tmp_path, lambda d: LECTURAS["ilegible"], texto="Cliente en Lista Gris")
        assert entrada["denegacion"]["fuente"]["origen"] == "texto_denegacion"
        assert "se usa el texto pegado" in entrada["aviso_captura"] and entrada["decision"] == "valida"

    def test_sin_captura_legible_ni_texto_se_pide(self, tmp_path):
        _, entrada = _servicio(tmp_path, lambda d: LECTURAS["ilegible"])
        assert entrada["decision"] == "pedir_dato"
        assert "captura del mensaje de denegación" in entrada["faltantes"]
        assert "hay que pedir la captura" in entrada["aviso_captura"]

    def test_si_el_modelo_falla_con_la_imagen_se_usa_el_texto(self, tmp_path):
        _, entrada = _servicio(tmp_path, lambda d: None, texto="Cliente en Lista Gris")
        assert entrada["denegacion"]["fuente"]["origen"] == "texto_denegacion"
        assert entrada["aviso_captura"].startswith("El modelo no pudo leer la captura")

    def test_sin_lector_configurado_se_usa_el_texto(self, tmp_path):
        _, entrada = _servicio(tmp_path, None, texto="Cliente en Lista Gris")
        assert "no está disponible" in entrada["aviso_captura"]

    def test_captura_alterada_no_se_usa(self, tmp_path):
        llamadas = []
        falsos = Falsos()
        grafo = construir_grafo(
            Agentes(falsos.extraer, falsos.investigar, falsos.dictaminar, falsos.redactar, llamadas.append),
            InMemorySaver(),
        )
        ruta, huella = guardar_captura(tmp_path, "c", _imagen())
        Path(ruta).write_bytes(_imagen(tamano=(9, 9)))  # alguien cambió el archivo
        solicitud = Solicitud(
            correo_original=CORREO, mensaje_denegacion="Lista Gris", captura_ruta=ruta, captura_sha256=huella
        )
        entrada = ServicioCasos(grafo).iniciar("c", solicitud).pausa["entrada"]
        assert llamadas == [] and "sha256" in entrada["aviso_captura"]

    def test_la_imagen_no_aporta_datos_del_cliente(self, tmp_path):
        # Aunque la transcripción traiga un NIT, los datos solo salen del correo verificado.
        lector = lambda d: LecturaCaptura(  # noqa: E731
            legible=True, transcripcion="Cliente NIT 9999999-9 en Lista Gris.", lista_detectada="Lista Gris"
        )
        _, entrada = _servicio(tmp_path, lector)
        assert entrada["datos"]["nit"]["valor"] == "4521873-0"  # el del correo
        assert entrada["datos"]["nit"]["fuente"]["origen"] == "correo"


def test_la_analista_puede_pegar_el_mensaje_en_la_confirmacion(tmp_path):
    _, entrada_json = _servicio(tmp_path, lambda d: LECTURAS["ilegible"])
    from validacion.esquemas import ResultadoReceptor

    entrada = ResultadoReceptor.model_validate(entrada_json)
    nueva, cambios = aplicar_confirmacion(entrada, ConfirmacionEntrada(denegacion="Cliente en Lista Gris."))
    assert nueva.decision == "valida" and nueva.denegacion.fuente.origen == "formulario"
    assert cambios[0].campo == "mensaje_denegacion"


def test_capturas_sinteticas_versionadas():
    nombres = {p.name for p in EJEMPLOS.glob("*.png")}
    assert nombres == {
        "captura_lista_gris.png",
        "captura_lista_negra.png",
        "captura_lista_referencia.png",
        "captura_ilegible.png",
        "captura_inyeccion.png",
    }
    assert "pendiente #17" in (EJEMPLOS / "LEEME.md").read_text(encoding="utf-8").lower()
