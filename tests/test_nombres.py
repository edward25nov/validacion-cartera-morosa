"""Comparación de nombres con los ejemplos de la hoja 4 (nombres inventados por el equipo)."""

import pytest

from validacion.nombres import Nombre, comparar, nombre_completo_coincide, normalizar


def n(pn="", sn="", pa="", sa=""):
    return Nombre.de(primer_nombre=pn, segundo_nombre=sn, primer_apellido=pa, segundo_apellido=sa)


@pytest.mark.parametrize(
    ("lista", "consultado", "nivel"),
    [
        (n("José", "", "Pérez", "López"), n("Jose", "", "Perez", "Lopez"), "exacta"),  # h4 Ej.: tilde
        (n("María", "", "López", "García"), n("María", "", "García", "López"), "orden_distinto"),  # h4 #1
        (n("Ana", "Lucía", "Ramírez", "Soto"), n("Ana", "", "Ramírez", "Soto"), "parcial"),  # h4 #2
        (n("Carlos", "", "Méndez", "Ruiz"), n("Carlos", "", "Méndez", ""), "parcial"),  # h4 #3
        (n("Juan", "Francisco", "Díaz", ""), n("Juan", "F.", "Díaz", ""), "parcial"),  # h4 #5
        (n("Luis", "", "Alvarado", ""), n("Luis", "", "Alvardo", ""), "parcial"),  # h4 #6
        (n("Pedro", "", "Gómez", "Castillo"), n("Pedro", "", "Gómez", "Castillo"), "exacta"),  # h4 #7
        (n("Rosa", "", "Hernández", "Cruz"), n("Rosa", "", "Hernández", "Cruz"), "exacta"),  # casada fuera
        (n("Rosa", "", "Hernández", "Cruz"), n("Rosa", "", "Hernández", "Ruiz"), "distinta"),
        (n("Ana", "", "Toj", "Batz"), n("Elena", "", "Toj", "Batz"), "distinta"),
        (n("Carlos", "", "Ruiz", ""), n("Carlos", "", "Ruth", ""), "distinta"),
    ],
)
def test_niveles_de_la_hoja_4(lista, consultado, nivel):
    assert comparar(lista, consultado)[0] == nivel


def test_el_detalle_dice_que_depende_del_nit():
    nivel, detalle = comparar(n("Ana", "Lucía", "Ramírez", "Soto"), n("Ana", "", "Ramírez", "Soto"))
    assert nivel == "parcial" and "segundo nombre: falta" in detalle and "NIT/DPI" in detalle


def test_normalizar():
    assert normalizar(" josé  F. ") == "JOSE F"


def test_nombre_completo_de_la_sat():
    sat = "ROSA AMELIA COC CAAL"
    assert nombre_completo_coincide(sat, n("Rosa", "Amelia", "Coc", "Caal"))
    assert nombre_completo_coincide(sat, n("Rosa", "", "Coc", "Caal"))  # falta un componente
    assert not nombre_completo_coincide(sat, n("Rosa", "", "Caal", "Coc"))  # orden distinto
    assert not nombre_completo_coincide("", n("Rosa"))
