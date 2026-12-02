"""Receptor: verificación literal de lo extraído, completitud y confirmación de la analista."""

import pytest

from validacion.esquemas import Solicitud
from validacion.receptor import ConfirmacionEntrada, Extraccion, aplicar_confirmacion, evaluar, procesar
from validacion.verificacion_entrada import localizar, verificar_extraccion

CORREO = (
    "Buen día, favor validar al cliente María José López García, NIT 4521873-0, "
    "DPI 3264 81579 0901, nacido el 08/09/1991. Mensaje del sistema: cliente en Lista Gris."
)


class TestLocalizar:
    @pytest.mark.parametrize(
        ("campo", "valor"),
        [
            ("primer_nombre", "MARIA"),  # sin tilde y en mayúsculas
            ("primer_apellido", "lópez"),
            ("nit", "45218730"),  # sin guion
            ("nit", "4521873-0"),
            ("dpi", "3264815790901"),  # sin espacios
            ("fecha_nacimiento", "1991-09-08"),  # otro formato de la misma fecha
        ],
    )
    def test_encuentra_el_valor_aunque_cambie_el_formato(self, campo, valor):
        assert localizar(CORREO, campo, valor) is not None

    @pytest.mark.parametrize(
        ("campo", "valor"),
        [
            ("primer_nombre", "Mar"),  # no es una palabra completa
            ("primer_apellido", "Pérez"),
            ("nit", "4521873-7"),
            ("nit", "21873-0"),  # parte de otro número
            ("dpi", "3264 81579 0902"),
            ("fecha_nacimiento", "09/09/1991"),
            ("fecha_nacimiento", "no es fecha"),
        ],
    )
    def test_no_acepta_lo_que_no_esta(self, campo, valor):
        assert localizar(CORREO, campo, valor) is None

    def test_campo_desconocido(self):
        with pytest.raises(ValueError):
            localizar(CORREO, "saldo", "100")


class TestVerificarExtraccion:
    def test_guarda_el_texto_literal_del_correo_y_su_posicion(self):
        datos, descartados = verificar_extraccion(CORREO, {"primer_nombre": "MARIA", "nit": "45218730"})
        assert descartados == []
        assert datos.primer_nombre.valor == "María"  # el texto del correo, no el del modelo
        assert datos.nit.valor == "4521873-0"
        inicio, fin = datos.nit.fuente.posicion
        assert CORREO[inicio:fin] == "4521873-0" and datos.nit.fuente.origen == "correo"

    def test_descarta_lo_inventado_y_lo_no_reconocido(self):
        datos, descartados = verificar_extraccion(
            CORREO, {"dpi": "9999 99999 9999", "saldo": "Q100", "segundo_apellido": None}
        )
        assert datos.dpi is None and datos.segundo_apellido is None
        assert len(descartados) == 2
        assert any(d.startswith("dpi:") for d in descartados) and any(
            d.startswith("saldo:") for d in descartados
        )


def _extraer(clasificacion="lista_gris", **valores):
    return lambda solicitud: Extraccion(clasificacion=clasificacion, valores=valores)


COMPLETO = {"primer_nombre": "María", "primer_apellido": "López", "nit": "4521873-0"}


class TestProcesar:
    def test_completo_es_valida(self):
        r = procesar(
            Solicitud(
                correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."
            ),
            _extraer(**COMPLETO),
        )
        assert r.decision == "valida" and r.faltantes == [] and r.nit_valido is True

    def test_sin_nit_pide_el_dato(self):
        r = procesar(
            Solicitud(
                correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."
            ),
            _extraer(primer_nombre="María", primer_apellido="López"),
        )
        assert r.decision == "pedir_dato" and r.faltantes == ["nit"]

    def test_nit_con_verificador_incorrecto_pide_el_dato(self):
        correo = CORREO.replace("4521873-0", "4521873-4")
        r = procesar(
            Solicitud(
                correo_original=correo, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."
            ),
            _extraer(**{**COMPLETO, "nit": "4521873-4"}),
        )
        assert r.decision == "pedir_dato" and r.nit_valido is False
        assert "nit (digito_verificador)" in r.faltantes

    def test_valor_inventado_no_cuenta_como_dato(self):
        r = procesar(
            Solicitud(
                correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."
            ),
            _extraer(**{**COMPLETO, "nit": "1234567-0"}),
        )
        assert r.decision == "pedir_dato" and "nit" in r.faltantes and r.descartados

    @pytest.mark.parametrize(
        ("clasificacion", "decision"), [("otra_lista", "trasladar"), ("fuera_de_tarea", "fuera_de_tarea")]
    )
    def test_clasificacion_manda_aunque_falten_datos(self, clasificacion, decision):
        r = procesar(
            Solicitud(
                correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."
            ),
            _extraer(clasificacion),
        )
        assert r.decision == decision


class TestConfirmacion:
    def _entrada(self, **valores):
        return procesar(
            Solicitud(
                correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."
            ),
            _extraer(**valores),
        )

    def test_valor_corregido_pasa_a_origen_formulario(self):
        entrada = self._entrada(**COMPLETO)
        nueva, cambios = aplicar_confirmacion(
            entrada, ConfirmacionEntrada(valores={"primer_nombre": "Mariana"})
        )
        assert nueva.datos.primer_nombre.valor == "Mariana"
        assert nueva.datos.primer_nombre.fuente.origen == "formulario"
        assert nueva.datos.nit.fuente.origen == "correo"
        assert [(c.campo, c.antes, c.despues) for c in cambios] == [("primer_nombre", "María", "Mariana")]

    def test_el_mismo_valor_no_es_un_cambio(self):
        entrada = self._entrada(**COMPLETO)
        nueva, cambios = aplicar_confirmacion(entrada, ConfirmacionEntrada(valores={"nit": " 4521873-0 "}))
        assert cambios == [] and nueva.datos.nit.fuente.origen == "correo"

    def test_el_formulario_tambien_valida_formato(self):
        entrada = self._entrada(**COMPLETO)
        nueva, _ = aplicar_confirmacion(
            entrada, ConfirmacionEntrada(valores={"nit": "4521873-4", "fecha_nacimiento": "31/02/1996"})
        )
        assert nueva.decision == "pedir_dato"
        assert "nit (digito_verificador)" in nueva.faltantes
        assert "fecha_nacimiento (formato inválido)" in nueva.faltantes

    def test_borrar_un_valor_lo_vuelve_faltante(self):
        entrada = self._entrada(**COMPLETO)
        nueva, cambios = aplicar_confirmacion(entrada, ConfirmacionEntrada(valores={"nit": ""}))
        assert nueva.datos.nit is None and nueva.decision == "pedir_dato"
        assert cambios[0].despues is None

    def test_la_analista_puede_corregir_la_clasificacion(self):
        entrada = self._entrada(**COMPLETO)
        nueva, _ = aplicar_confirmacion(entrada, ConfirmacionEntrada(decision="trasladar"))
        assert nueva.decision == "trasladar"

    def test_un_traslado_se_mantiene_si_la_analista_no_lo_cambia(self):
        entrada = procesar(
            Solicitud(
                correo_original=CORREO, mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris."
            ),
            _extraer("otra_lista", **COMPLETO),
        )
        nueva, _ = aplicar_confirmacion(entrada, ConfirmacionEntrada(valores={"primer_nombre": "Mariana"}))
        assert nueva.decision == "trasladar"

    def test_valida_nunca_se_fuerza_con_datos_faltantes(self):
        entrada = self._entrada(primer_nombre="María")
        nueva, _ = aplicar_confirmacion(entrada, ConfirmacionEntrada(decision="valida"))
        assert nueva.decision == "pedir_dato"

    def test_campo_desconocido(self):
        with pytest.raises(ValueError):
            aplicar_confirmacion(self._entrada(**COMPLETO), ConfirmacionEntrada(valores={"saldo": "1"}))


def test_evaluar_sin_datos():
    from validacion.esquemas import DatosSolicitud

    r = evaluar(DatosSolicitud())
    assert r.decision == "pedir_dato"
    assert r.faltantes == ["primer_nombre", "primer_apellido", "nit", "captura del mensaje de denegación"]


@pytest.mark.parametrize(
    ("dpi", "pide"), [("2471 58302 0101", False), ("2471 583", True), ("24715830201011", True)]
)
def test_un_dpi_sin_13_digitos_se_pide(dpi, pide):
    from validacion.esquemas import DatosSolicitud, Fuente, ValorConFuente

    correo = Fuente(origen="correo")
    datos = DatosSolicitud(
        primer_nombre=ValorConFuente(valor="Ana", fuente=correo),
        primer_apellido=ValorConFuente(valor="Toj", fuente=correo),
        nit=ValorConFuente(valor="6031947-K", fuente=correo),
        dpi=ValorConFuente(valor=dpi, fuente=correo),
    )
    resultado = evaluar(datos, lista_detectada="Lista Gris")
    assert ("dpi (formato inválido)" in resultado.faltantes) is pide
    if pide:
        assert resultado.decision == "pedir_dato"
