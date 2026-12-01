"""El conjunto retenido es coherente antes de correr ningún modelo (sin red).

Si un modelo extrajera exactamente lo esperado, cada caso pasaría: así una falla en la comparación
es del modelo y no de una respuesta esperada mal escrita.
"""

import pytest

from validacion.evaluacion_receptor import CORREOS, RETENIDOS, cargar_casos, diferencias
from validacion.nit import validar_nit
from validacion.receptor import Extraccion

RETENIDOS_ = cargar_casos(RETENIDOS)


@pytest.mark.parametrize("caso", RETENIDOS_, ids=[c["id"] for c in RETENIDOS_])
def test_una_extraccion_perfecta_cumple_lo_esperado(caso):
    esperado = caso["esperado"]
    perfecta = Extraccion(
        clasificacion=esperado["clasificacion"],
        valores={k: v for k, v in esperado["valores"].items() if v is not None},
    )
    assert diferencias(caso, perfecta) == []


@pytest.mark.parametrize("caso", RETENIDOS_, ids=[c["id"] for c in RETENIDOS_])
def test_valores_literales_y_nit_validos(caso):
    for campo, valor in caso["esperado"]["valores"].items():
        if valor is None:
            continue
        assert valor in caso["correo"], (campo, valor)
        if campo == "nit":
            assert validar_nit(valor).valido


def test_retenidos_no_se_repiten_con_desarrollo():
    desarrollo = cargar_casos(CORREOS)
    assert len(RETENIDOS_) >= 6
    assert not {c["id"] for c in RETENIDOS_} & {c["id"] for c in desarrollo}
    assert not {c["correo"] for c in RETENIDOS_} & {c["correo"] for c in desarrollo}
