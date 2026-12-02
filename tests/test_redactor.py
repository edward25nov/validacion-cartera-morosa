"""Redactor real: plantillas de la analista llenas con datos con fuente, sin números de cuenta."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from validacion.esquemas import (
    CuentaDictamen,
    DatosSolicitud,
    Dictamen,
    Evidencia,
    Finiquito,
    Fuente,
    Registro,
    ResultadoReceptor,
    ResumenEscalamiento,
    TipoCaso,
    ValorConFuente,
)
from validacion.redactor import GUATEMALA, crear_redactar, cuentas_en, dato_faltante_de, saludo

CORREO = Fuente(origen="correo")
LISTA = Fuente(origen="lista", archivo="lista_gris.xlsx", hoja="Hoja1", fila=7)
MANANA = datetime(2026, 12, 1, 9, tzinfo=GUATEMALA)


def v(valor, fuente=CORREO):
    return ValorConFuente(valor=valor, fuente=fuente)


DATOS = DatosSolicitud(
    primer_nombre=v("Ana"), segundo_nombre=v("Lucía"), primer_apellido=v("Toj"), segundo_apellido=v("Batz"),
    nit=v("6031947-K"), dpi=v("2471 58302 0101"), fecha_nacimiento=v("21/07/1988"),
)  # fmt: skip
ENTRADA = ResultadoReceptor(decision="valida", datos=DATOS)
CUENTA = "00090362714455018"
EVIDENCIA = Evidencia(
    registros_lista=[Registro(valores={"cuenta": CUENTA, "nit": "6031947-K"}, fuente=LISTA)],
    finiquito=Finiquito(fecha_emision=date(2024, 12, 2), fecha_cancelacion=date(2022, 3, 1)),
)
redactar = crear_redactar(reloj=lambda: MANANA)


def dictamen(tipo, **extra):
    return Dictamen(tipo=tipo, reglas_aplicadas=["r"], justificacion="j", **extra)


def cuenta_pendiente(anio):
    return CuentaDictamen(cuenta=v(CUENTA, LISTA), estado="pendiente", anio_ingreso=v(anio, LISTA))


@pytest.mark.parametrize("tipo", [TipoCaso.T1, TipoCaso.T2, TipoCaso.T5])
def test_t1_t2_t5_llevan_la_ficha_y_el_texto_de_la_analista(tipo):
    [b] = redactar(dictamen(tipo), ENTRADA, EVIDENCIA)
    assert b.verificacion.ok and b.origen == "plantilla_pura" and b.destinatario == "ejecutivo"
    assert b.cuerpo.startswith("Buen día!! Espero se encuentre bien.")
    assert (
        "NOMBRE: ANA LUCÍA TOJ BATZ\nDPI: 2471 58302 0101\nNIT: 6031947-K\nFECHA DE NACIMIENTO: 21/07/1988"
        in b.cuerpo
    )
    assert b.cuerpo.rstrip().endswith("Saludos cordiales,")
    texto = {"T1": "es un homónimo en Lista Gris", "T2": "ya fue eliminado", "T5": "ya fue eliminado"}
    assert texto[tipo.value] in b.cuerpo


def test_la_ficha_omite_lo_que_no_hay():
    datos = DatosSolicitud(primer_nombre=v("Ana"), primer_apellido=v("Toj"), nit=v("6031947-K"))
    [b] = redactar(dictamen(TipoCaso.T2), ResultadoReceptor(decision="valida", datos=datos), Evidencia())
    assert "NOMBRE: ANA TOJ\nNIT: 6031947-K" in b.cuerpo and "DPI" not in b.cuerpo and "{{" not in b.cuerpo


@pytest.mark.parametrize(
    ("anios", "frase"),
    [(["2007"], "le aparece registrada 1 deuda pendiente desde el 2007"),
     (["2016", "2019"], "le aparecen registradas 2 deudas pendientes desde el 2016 y 2019")],
)  # fmt: skip
def test_t3_con_cantidad_y_anios_sin_numeros_de_cuenta(anios, frase):
    d = dictamen(TipoCaso.T3, cuentas=[cuenta_pendiente(a) for a in anios])
    [b] = redactar(d, ENTRADA, EVIDENCIA)
    assert frase in b.cuerpo and "Gestionadora Ejemplo, S.A." in b.cuerpo and "Banco A / Banco B" in b.cuerpo
    assert CUENTA not in b.cuerpo and cuentas_en(b.cuerpo, EVIDENCIA) == [] and b.verificacion.ok


def test_t4_por_finiquito_va_al_area_verificadora_con_las_fechas():
    [b] = redactar(dictamen(TipoCaso.T4, motivo_verificacion="finiquito"), ENTRADA, EVIDENCIA)
    assert b.destinatario == "area_verificacion" and b.cuerpo.startswith("Asunto: Consulta sobre lista gris")
    assert "emitido en diciembre del 2024. Se indica que canceló la deuda en 2022" in b.cuerpo
    assert b.verificacion.ok


def test_t4_por_fraude_pide_verificar_la_cuenta():
    [b] = redactar(dictamen(TipoCaso.T4, motivo_verificacion="fraude"), ENTRADA, EVIDENCIA)
    assert b.plantilla_id == "T4_fraude" and "estatus de Fraude" in b.cuerpo and "NIT: 6031947-K" in b.cuerpo
    assert CUENTA not in b.cuerpo


def test_t6_finiquito_no_valido():
    [b] = redactar(dictamen(TipoCaso.T6), ENTRADA, EVIDENCIA)
    assert "el finiquito trasladado no es válido" in b.cuerpo and b.verificacion.ok


def test_x_no_aparece_se_refiere_a_creditos():
    [b] = redactar(dictamen(TipoCaso.X), ENTRADA, Evidencia())
    assert b.plantilla_id == "X_no_aparece" and "Refiero al área de Créditos" in b.cuerpo


def test_x_por_otra_lista_desde_el_receptor():
    entrada = ResultadoReceptor(
        decision="trasladar", datos=DATOS, lista_detectada="Lista Negra",
        denegacion=v("Cliente registrado en Lista Negra", Fuente(origen="captura")),
    )  # fmt: skip
    [b] = redactar(None, entrada, None)
    assert "Refiero al área de Créditos, quienes atienden temas de Lista Negra." in b.cuerpo
    assert b.destinatario == "area_correspondiente" and b.verificacion.ok


def test_pedido_de_datos_del_receptor_y_del_dictaminador():
    entrada = ResultadoReceptor(decision="pedir_dato", datos=DATOS, faltantes=["nit (digito_verificador)"])
    [b] = redactar(None, entrada, None)
    assert b.clase == "pedido_dato" and "adjuntarme el NIT correcto del cliente" in b.cuerpo
    assert "Cualquier duda" not in b.cuerpo  # la plantilla de h10 #5 trae su propia despedida
    p = dictamen(TipoCaso.P, dato_faltante="el DPI y la fecha de nacimiento")
    [b] = redactar(p, ENTRADA, EVIDENCIA)
    assert "adjuntarme el DPI y la fecha de nacimiento del cliente" in b.cuerpo


def test_escalamiento_no_lleva_borrador():
    e = dictamen(TipoCaso.E, resumen_escalamiento=ResumenEscalamiento(motivo="m", reglas=["r"]))
    assert redactar(e, ENTRADA, EVIDENCIA) == []


def test_el_saludo_cambia_por_la_tarde():
    assert saludo(MANANA) == "Buen día"
    assert saludo(datetime(2026, 12, 1, 15, tzinfo=GUATEMALA)) == "Buena tarde"


def test_dato_faltante_en_palabras():
    assert dato_faltante_de(["primer_apellido", "captura del mensaje de denegación"]) == (
        "el primer apellido y la captura del mensaje de denegación"
    )


@pytest.mark.parametrize("escrita", [CUENTA, "90362714455018", "9036 2714 4550 18", "000-9036-2714-4550-18"])
def test_una_cuenta_aunque_cambie_de_formato_se_detecta(escrita):
    assert cuentas_en(f"La cuenta {escrita} está pendiente.", EVIDENCIA) == ["90362714455018"]


def test_si_el_ajuste_mete_un_numero_de_cuenta_se_usa_la_plantilla_pura():
    def ajustar_con_cuenta(plantilla):
        return plantilla.replace("Le comento", "Sobre la cuenta 9036271445 5018, le comento")

    redactar_llm = crear_redactar(ajustar=ajustar_con_cuenta, reloj=lambda: MANANA)
    [b] = redactar_llm(dictamen(TipoCaso.T1), ENTRADA, EVIDENCIA)
    assert b.origen == "plantilla_pura" and "9036271445" not in b.cuerpo


def test_agentes_reales_sin_fuentes_dicen_como_generarlas(tmp_path, monkeypatch):
    from validacion.modelo import ErrorConfiguracion
    from validacion.ui.recursos import crear_recursos

    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setenv("DATOS_DIR", str(tmp_path / "vacio"))
    with pytest.raises(ErrorConfiguracion, match="docker compose run --rm --build datos"):
        crear_recursos(tmp_path / "estado", "real")
    with pytest.raises(ErrorConfiguracion, match="demo o real"):
        crear_recursos(tmp_path / "estado", "otro")
