"""Redactor: verificación de cifras y respaldo determinista con la plantilla pura."""

import pytest

from validacion.esquemas import Fuente, ValorConFuente
from validacion.redaccion import (
    marcadores,
    oraciones_bloqueadas,
    redactar_con_respaldo,
    rellenar,
    verificar_ajuste,
    verificar_borrador,
)

F = Fuente(origen="lista", archivo="lista.xlsx", fila=12, columna="NIT")
CAMPOS = {
    "NOMBRE": ValorConFuente(valor="MARIA LOPEZ", fuente=F),
    "NIT": ValorConFuente(valor="4521873-0", fuente=F),
    "DPI": ValorConFuente(valor="3264 81579 0901", fuente=F),
    "FECHA_NACIMIENTO": ValorConFuente(valor="08/09/1991", fuente=F),
}
PLANTILLA = (
    "Buen día. Se validó y el cliente ya fue eliminado de Lista Gris.\n"
    "NOMBRE: {{NOMBRE}}\nDPI: {{DPI}}\nNIT: {{NIT}}\nFECHA DE NACIMIENTO: {{FECHA_NACIMIENTO}}"
)


def test_rellenar_y_marcadores():
    assert marcadores(PLANTILLA) == {"NOMBRE", "DPI", "NIT", "FECHA_NACIMIENTO"}
    texto = rellenar(PLANTILLA, CAMPOS)
    assert "4521873-0" in texto and "{{" not in texto


def test_rellenar_sin_valor_falla():
    with pytest.raises(KeyError, match="NIT"):
        rellenar("NIT: {{NIT}}", {})


class TestVerificarBorrador:
    def test_texto_con_datos_de_la_fuente_pasa(self):
        assert verificar_borrador(rellenar(PLANTILLA, CAMPOS), CAMPOS, PLANTILLA).ok

    def test_una_cifra_inventada_falla(self):
        texto = rellenar(PLANTILLA, CAMPOS) + "\nCuenta: 00041275903386214"
        v = verificar_borrador(texto, CAMPOS, PLANTILLA)
        assert not v.ok and v.no_encontrados == ["00041275903386214"]

    def test_un_nit_alterado_falla(self):
        texto = rellenar(PLANTILLA, CAMPOS).replace("4521873-0", "4521873-8")
        assert not verificar_borrador(texto, CAMPOS, PLANTILLA).ok

    def test_cifras_del_texto_fijo_de_la_plantilla_se_permiten(self):
        plantilla = "Atención 24 horas al 1500. NIT: {{NIT}}"
        assert verificar_borrador(rellenar(plantilla, CAMPOS), CAMPOS, plantilla).ok

    def test_una_cifra_corta_contenida_en_otro_valor_no_basta(self):
        # «4» y «52» están dentro del NIT 4521873-0, pero no son un valor con fuente.
        texto = rellenar(PLANTILLA, CAMPOS) + "\nTiene 4 cuentas desde hace 52 meses"
        v = verificar_borrador(texto, CAMPOS, PLANTILLA)
        assert v.no_encontrados == ["4", "52"]

    def test_fecha_en_otro_formato_se_acepta(self):
        texto = rellenar(PLANTILLA, CAMPOS).replace("08/09/1991", "08-09-1991")
        assert verificar_borrador(texto, CAMPOS, PLANTILLA).ok

    def test_marcador_sin_reemplazar_falla(self):
        assert not verificar_borrador("NIT: {{NIT}}", CAMPOS).ok


class TestRespaldo:
    def test_ajuste_correcto_del_modelo_se_usa(self):
        r = redactar_con_respaldo(
            PLANTILLA, CAMPOS, lambda p: p.replace("Buen día.", "Buenas tardes, espero se encuentre bien.")
        )
        assert r.origen == "llm" and r.intentos_llm == 1 and r.verificacion.ok
        assert r.cuerpo.startswith("Buenas tardes")

    def test_si_el_modelo_inventa_un_dato_se_reintenta_y_luego_se_usa_la_plantilla(self):
        llamadas = []

        def inventa(p):
            llamadas.append(p)
            return p + "\nSaldo pendiente: Q 4,500.00"

        r = redactar_con_respaldo(PLANTILLA, CAMPOS, inventa)
        assert len(llamadas) == 2 and r.intentos_llm == 2
        assert r.origen == "plantilla_pura" and r.verificacion.ok and "4,500" not in r.cuerpo

    def test_si_el_modelo_pierde_un_marcador_se_usa_la_plantilla(self):
        r = redactar_con_respaldo(PLANTILLA, CAMPOS, lambda p: p.replace("{{DPI}}", "3264 81579 0901"))
        assert r.origen == "plantilla_pura"

    def test_si_el_modelo_falla_se_usa_la_plantilla(self):
        def falla(p):
            raise TimeoutError("sin respuesta")

        r = redactar_con_respaldo(PLANTILLA, CAMPOS, falla)
        assert r.origen == "plantilla_pura" and r.intentos_llm == 2 and r.verificacion.ok

    def test_sin_modelo_se_usa_la_plantilla(self):
        r = redactar_con_respaldo(PLANTILLA, CAMPOS, None)
        assert r.origen == "plantilla_pura" and r.intentos_llm == 0


T3 = (
    "Le comento que al cliente le aparece registrada {{N_CUENTAS}} deuda pendiente desde el {{ANIO}}.\n"
    "Para solicitar el finiquito deberá comunicarse con la gestionadora."
)
CAMPOS_T3 = {
    "N_CUENTAS": ValorConFuente(valor="1", fuente=F),
    "ANIO": ValorConFuente(valor="2011", fuente=F),
}


class TestVerificarAjuste:
    def test_agregar_que_ya_fue_eliminado_a_un_t3_activa_el_respaldo(self):
        r = redactar_con_respaldo(T3, CAMPOS_T3, lambda p: p + " El cliente ya fue eliminado de la lista.")
        assert r.origen == "plantilla_pura"
        assert any("eliminad" in m for m in r.motivos_respaldo)

    def test_un_nombre_propio_inventado_activa_el_respaldo(self):
        r = redactar_con_respaldo(
            T3, CAMPOS_T3, lambda p: p.replace("Le comento", "Estimado Sr. Pérez, le comento")
        )
        assert r.origen == "plantilla_pura"
        assert any("Pérez" in m for m in r.motivos_respaldo)

    def test_quitar_una_frase_de_dictamen_activa_el_respaldo(self):
        t6 = "Le comento que el finiquito trasladado no es válido. Saludos."
        r = redactar_con_respaldo(t6, {}, lambda p: p.replace(" no es válido", " está en revisión"))
        assert r.origen == "plantilla_pura" and any("quitadas" in m for m in r.motivos_respaldo)

    def test_cambiar_el_estilo_sin_tocar_datos_ni_dictamen_se_acepta(self):
        r = redactar_con_respaldo(
            T3,
            CAMPOS_T3,
            lambda p: "Buenas tardes, espero se encuentre bien. " + p.replace("Le comento", "le comento"),
        )
        assert r.origen == "llm" and r.motivos_respaldo == ()

    def test_mayuscula_al_inicio_de_oracion_no_es_nombre_propio(self):
        assert verificar_ajuste(T3, "Gracias. " + T3) == []

    def test_frases_con_y_sin_tilde_son_las_mismas(self):
        assert verificar_ajuste("El cliente es homónimo.", "El cliente es HOMONIMO.") == []


class TestOracionesBloqueadas:
    def test_negar_la_oracion_de_un_t2_activa_el_respaldo(self):
        # El conjunto de frases no cambia ({eliminad} sigue presente), pero el sentido sí.
        r = redactar_con_respaldo(
            PLANTILLA,
            CAMPOS,
            lambda p: p.replace(
                "Se validó y el cliente ya fue eliminado", "Se validó y el cliente aún no ha sido eliminado"
            ),
        )
        assert r.origen == "plantilla_pura"
        assert any("oraciones de dictamen alteradas" in m for m in r.motivos_respaldo)

    def test_un_prefijo_que_niega_la_oracion_activa_el_respaldo(self):
        r = redactar_con_respaldo(
            PLANTILLA, CAMPOS, lambda p: p.replace("Se validó y", "No es cierto que se validó y")
        )
        assert r.origen == "plantilla_pura"
        assert any("oraciones de dictamen alteradas" in m for m in r.motivos_respaldo)

    def test_negar_la_oracion_de_un_t6_activa_el_respaldo(self):
        t6 = "Buen día. Le comento que el finiquito trasladado no es válido. Saludos cordiales."
        r = redactar_con_respaldo(t6, {}, lambda p: p.replace("no es válido", "es válido"))
        assert r.origen == "plantilla_pura"

    def test_mayusculas_tildes_y_espacios_no_alteran_la_oracion(self):
        t6 = "Le comento que el finiquito trasladado no es válido."
        assert (
            verificar_ajuste(t6, "Buenas tardes.  LE COMENTO que el finiquito   trasladado no es valido!")
            == []
        )

    def test_solo_se_bloquean_las_oraciones_con_dictamen(self):
        t6 = "Buen día. Le comento que el finiquito trasladado no es válido. Saludos cordiales."
        assert oraciones_bloqueadas(t6) == ["Le comento que el finiquito trasladado no es válido."]
