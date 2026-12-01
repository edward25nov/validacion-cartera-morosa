import pytest

from validacion.nit import (
    MotivoNIT,
    calcular_digito_verificador,
    es_valido,
    mismo_nit,
    normalizar_nit,
    validar_nit,
)


def _con_dv(cuerpo: str) -> str:
    return f"{cuerpo}-{calcular_digito_verificador(cuerpo)}"


class TestDigitoVerificador:
    def test_calculo_manual(self):
        # 4521873: 3*2 + 7*3 + 8*4 + 1*5 + 2*6 + 5*7 + 4*8 = 143; 143 % 11 = 0; (11 - 0) % 11 = 0
        assert calcular_digito_verificador("4521873") == "0"

    def test_residuo_diez_es_k(self):
        # Residuo 1 → 11 - 1 = 10 → se escribe K.
        cuerpos_k = [str(n) for n in range(1, 2000) if calcular_digito_verificador(str(n)) == "K"]
        assert cuerpos_k, "debe existir al menos un cuerpo con verificador K"
        cuerpo = cuerpos_k[0]
        suma = sum(int(d) * p for d, p in zip(reversed(cuerpo), range(2, len(cuerpo) + 2), strict=True))
        assert suma % 11 == 1

    def test_residuo_cero_es_cero(self):
        cuerpos = [str(n) for n in range(1, 2000)]
        cero = next(c for c in cuerpos if calcular_digito_verificador(c) == "0")
        suma = sum(int(d) * p for d, p in zip(reversed(cero), range(2, len(cero) + 2), strict=True))
        assert suma % 11 == 0

    @pytest.mark.parametrize("cuerpo", ["", "12a4", "-123"])
    def test_cuerpo_no_numerico(self, cuerpo):
        with pytest.raises(ValueError):
            calcular_digito_verificador(cuerpo)


class TestNormalizacion:
    @pytest.mark.parametrize(
        "entrada",
        ["4521873-0", "45218730", " 4521873 - 0 ", "4.521.873-0", "004521873-0", 45218730],
    )
    def test_formatos_equivalentes(self, entrada):
        assert normalizar_nit(entrada) == "4521873-0"

    def test_k_minuscula(self):
        nit = _con_dv(next(str(n) for n in range(1000, 5000) if calcular_digito_verificador(str(n)) == "K"))
        assert normalizar_nit(nit.lower()) == nit
        assert normalizar_nit(nit.replace("-", "").lower()) == nit

    @pytest.mark.parametrize("entrada", [None, "", "   ", "abc", "12K4-5", "C/F", "1234-KK"])
    def test_texto_sin_forma_de_nit(self, entrada):
        assert normalizar_nit(entrada) is None

    def test_normaliza_aunque_el_verificador_este_mal(self):
        assert normalizar_nit("4521873-4") == "4521873-4"


class TestValidacion:
    def test_valido(self):
        r = validar_nit("4521873-0")
        assert r.valido and r.motivo is None and r.normalizado == "4521873-0"

    def test_verificador_incorrecto_informa_el_esperado(self):
        r = validar_nit("4521873-4")
        assert not r.valido
        assert r.motivo is MotivoNIT.DIGITO_VERIFICADOR
        assert r.esperado == "0"
        assert r.normalizado == "4521873-4"

    @pytest.mark.parametrize(
        ("entrada", "motivo"),
        [
            (None, MotivoNIT.VACIO),
            ("  ", MotivoNIT.VACIO),
            ("12A45-6", MotivoNIT.CARACTERES_INVALIDOS),
            ("123-4", MotivoNIT.MUY_CORTO),
        ],
    )
    def test_motivos(self, entrada, motivo):
        r = validar_nit(entrada)
        assert not r.valido and r.motivo is motivo

    @pytest.mark.parametrize("entrada", ["C/F", "c/f", "CF", "C.F.", " C / F "])
    def test_consumidor_final_tiene_motivo_propio(self, entrada):
        r = validar_nit(entrada)
        assert not r.valido and r.motivo is MotivoNIT.CONSUMIDOR_FINAL and r.normalizado is None

    def test_cui_de_13_digitos_usado_como_nit(self):
        # Comportamiento actual, pendiente de la pregunta #10 de la hoja 10: un CUI/DPI de 13 dígitos
        # se lee como cuerpo de 12 dígitos + verificador y, en general, no pasa el módulo 11.
        cui = "3264815790901"
        r = validar_nit(cui)
        assert r.normalizado == "326481579090-1"
        assert not r.valido and r.motivo is MotivoNIT.DIGITO_VERIFICADOR

    def test_minimo_de_cinco_caracteres(self):
        cuatro = _con_dv("1234")  # 5 caracteres sin guion
        assert es_valido(cuatro)
        assert validar_nit(_con_dv("123")).motivo is MotivoNIT.MUY_CORTO


class TestMismoNit:
    def test_mismo_con_distinto_formato(self):
        assert mismo_nit("4521873-0", "45218730")

    def test_ceros_a_la_izquierda_no_cambian_el_nit(self):
        # Los ceros a la izquierda no alteran el módulo 11, así que se descartan al normalizar.
        assert mismo_nit("0001234567-8", "1234567-8")
        assert calcular_digito_verificador("0001234567") == calcular_digito_verificador("1234567")

    def test_distinto(self):
        assert not mismo_nit("4521873-0", "4521874-9")

    def test_ilegible_nunca_es_igual(self):
        assert not mismo_nit(None, None)
        assert not mismo_nit("abc", "abc")
