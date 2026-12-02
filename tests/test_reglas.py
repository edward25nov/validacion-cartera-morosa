"""Dictaminador real (configs/reglas.yaml + reglas.py) con fuentes en memoria: una prueba por regla.

Todos los nombres, NIT, DPI y cuentas son inventados por el equipo; los NIT tienen dígito verificador válido.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from validacion.esquemas import DatosSolicitud, Finiquito, Fuente, Registro, TipoCaso, ValorConFuente
from validacion.fuentes import Fuentes
from validacion.investigador import crear_investigar
from validacion.nit import calcular_digito_verificador
from validacion.reglas import cargar_reglas, crear_dictaminar


def nit(cuerpo: str) -> str:
    return f"{cuerpo}-{calcular_digito_verificador(cuerpo)}"


NIT_A, NIT_B, NIT_C = nit("4718203"), nit("5904417"), nit("6610382")


def fila(origen: str, archivo: str, n: int, **valores) -> Registro:
    return Registro(
        valores={k: str(v) for k, v in valores.items()},
        fuente=Fuente(origen=origen, archivo=archivo, hoja="Hoja1", fila=n),
    )


def lista(nit_, cuenta, pn="ANA", sn="LUCIA", pa="TOJ", sa="BATZ", ingreso="10/05/2016", comentarios="", n=2):
    return fila(
        "lista", "lista_gris.xlsx", n, primer_nombre=pn, segundo_nombre=sn, primer_apellido=pa,
        segundo_apellido=sa, nit=nit_, cuenta=cuenta, fecha_ingreso=ingreso, comentarios=comentarios,
    )  # fmt: skip


def pago(nit_, cuenta, estatus="PAGADO", fecha="15/06/2023", n=2):
    return fila(
        "gestionadora", "gestionadora_1.xlsx", n, nit=nit_, cuenta=cuenta, estatus=estatus, fecha_pago=fecha
    )


def sat(nit_, dpi="2471 58302 0101", fecha="21/07/1988", nombre="ANA LUCIA TOJ BATZ", estado="ACTIVO"):
    return fila(
        "sat",
        "padron.xlsx",
        2,
        nit=nit_,
        dpi=dpi,
        nombre_completo=nombre,
        fecha_nacimiento=fecha,
        estado=estado,
    )


def datos(nit_=NIT_A, pn="Ana", sn="Lucía", pa="Toj", sa="Batz", dpi=None, fecha=None) -> DatosSolicitud:
    correo = Fuente(origen="correo")
    campos = dict(primer_nombre=pn, segundo_nombre=sn, primer_apellido=pa, segundo_apellido=sa, nit=nit_)
    campos.update(dpi=dpi, fecha_nacimiento=fecha)
    return DatosSolicitud(**{k: ValorConFuente(valor=v, fuente=correo) for k, v in campos.items() if v})


def dictaminar(fuentes: Fuentes, d: DatosSolicitud, verificacion=None, finiquito=None):
    evidencia = crear_investigar(fuentes)(d)
    if finiquito:
        evidencia = evidencia.model_copy(update={"finiquito": finiquito})
    return crear_dictaminar()(d, evidencia, verificacion), evidencia


F = Fuentes  # Fuentes(lista, gestionadora, sat)
FINIQUITO = Finiquito.model_validate({"fecha_emision": "2024-12-02", "fecha_cancelacion": "2022-03-01"})


# ------------------------------------------------------------------ gestionadora por cuenta (h10 #13)


def test_todas_pagadas_o_canceladas_es_t2():
    fuentes = F(
        [lista(NIT_A, "0001001"), lista(NIT_A, "0001002", n=3)],
        [pago(NIT_A, "1001"), pago(NIT_A, "1002", "CANCELADO", n=3)],
        [],
    )
    d, _ = dictaminar(fuentes, datos())
    assert d.tipo is TipoCaso.T2 and d.reglas_aplicadas == ["ID-NIT-Y-NOMBRE", "GE-TODAS-PAGADAS"]
    assert "regla de la analista" in d.justificacion


def test_sin_registro_en_la_gestionadora_es_t3_h10_7():
    d, _ = dictaminar(F([lista(NIT_A, "0001001")], [], []), datos())
    assert d.tipo is TipoCaso.T3 and len(d.cuentas) == 1 and d.cuentas[0].anio_ingreso.valor == "2016"


def test_pagos_parciales_son_t3_con_la_cantidad_pendiente():
    fuentes = F(
        [lista(NIT_A, "001"), lista(NIT_A, "002", ingreso="03/02/2019", n=3), lista(NIT_A, "003", n=4)],
        [pago(NIT_A, "001")],
        [],
    )
    d, _ = dictaminar(fuentes, datos())
    assert d.tipo is TipoCaso.T3 and d.reglas_aplicadas[-1] == "GE-PENDIENTES"
    assert sorted(c.anio_ingreso.valor for c in d.cuentas) == ["2016", "2019"]


def test_finiquito_con_cuentas_pendientes_es_t4_por_finiquito():
    d, _ = dictaminar(F([lista(NIT_A, "001")], [], []), datos(), finiquito=FINIQUITO)
    assert (
        d.tipo is TipoCaso.T4
        and d.motivo_verificacion == "finiquito"
        and d.reglas_aplicadas[-1] == "GE-FINIQUITO"
    )


@pytest.mark.parametrize(
    ("resultado", "tipo", "regla"), [("valido", "T5", "V-T5"), ("fraudulento", "T6", "V-T6")]
)
def test_resultado_de_la_verificacion_del_finiquito(resultado, tipo, regla):
    d, _ = dictaminar(F([lista(NIT_A, "001")], [], []), datos(), verificacion=resultado, finiquito=FINIQUITO)
    assert d.tipo.value == tipo and d.reglas_aplicadas[-1] == regla


def test_cuenta_con_otro_nit_en_la_gestionadora_es_e():
    d, _ = dictaminar(F([lista(NIT_A, "001")], [pago(NIT_B, "001")], []), datos())
    assert d.tipo is TipoCaso.E and d.reglas_aplicadas[-1] == "GE-NIT-DISTINTO"


def test_la_fecha_de_pago_anterior_al_ingreso_solo_advierte():
    fuentes = F([lista(NIT_A, "001", ingreso="10/05/2016")], [pago(NIT_A, "001", fecha="01/01/2015")], [])
    d, evidencia = dictaminar(fuentes, datos())
    assert d.tipo is TipoCaso.T2  # no decide (h10 #14)
    assert evidencia.advertencias and evidencia.advertencias[0].startswith("ADV-FECHA-PAGO")


# ------------------------------------------------------------------ supuestos del equipo (D27)


def test_a_fraude_pide_verificar_la_cuenta():
    d, _ = dictaminar(F([lista(NIT_A, "001")], [pago(NIT_A, "001", "FRAUDE")], []), datos())
    assert (
        d.tipo is TipoCaso.T4 and d.motivo_verificacion == "fraude" and d.reglas_aplicadas[-1] == "GE-FRAUDE"
    )
    assert "supuesto A del equipo" in d.justificacion and d.supuestos == ["A"]


@pytest.mark.parametrize(("resultado", "tipo"), [("cancelada", "T2"), ("pendiente", "T3")])
def test_a_resultado_de_la_verificacion_de_la_cuenta(resultado, tipo):
    fuentes = F([lista(NIT_A, "001")], [pago(NIT_A, "001", "FRAUDE")], [])
    d, _ = dictaminar(fuentes, datos(), verificacion=resultado)
    assert d.tipo.value == tipo
    assert (
        d.reglas_aplicadas[-1]
        == {"cancelada": "V-FRAUDE-CANCELADA", "pendiente": "V-FRAUDE-PENDIENTE"}[resultado]
    )
    assert len(d.cuentas) == (0 if resultado == "cancelada" else 1)


def test_a_fraude_con_finiquito_es_t6():
    fuentes = F([lista(NIT_A, "001")], [pago(NIT_A, "001", "FRAUDE")], [])
    d, _ = dictaminar(fuentes, datos(), finiquito=FINIQUITO)
    assert d.tipo is TipoCaso.T6 and d.reglas_aplicadas[-1] == "GE-FRAUDE-FINIQUITO"


def test_b_fallecido_se_escala():
    fuentes = F([lista(NIT_A, "001", comentarios="REGISTRADO COMO FALLECIDO EN LA SAT")], [], [])
    d, _ = dictaminar(fuentes, datos())
    assert d.tipo is TipoCaso.E and d.reglas_aplicadas[-1] == "ID-FALLECIDO"


def test_c_faltan_dpi_y_fecha_para_la_sat_pide_el_dato():
    fuentes = F([lista(NIT_B, "001")], [], [sat(NIT_B)])
    d, _ = dictaminar(fuentes, datos(nit_=NIT_A))
    assert d.tipo is TipoCaso.P and d.dato_faltante == "el DPI y la fecha de nacimiento"
    assert d.reglas_aplicadas == ["ID-SIN-DPI-FECHA"]


@pytest.mark.parametrize(
    ("comentario", "regla"),
    [
        ("PAGADO 15/03/2023", "GE-COMENTARIO-PAGADO"),
        ("PRESENTÓ FINIQUITO 01/02/2024", "GE-COMENTARIO-FINIQUITO"),
    ],
)
def test_d_comentario_que_contradice_a_la_gestionadora_se_escala(comentario, regla):
    d, _ = dictaminar(F([lista(NIT_A, "001", comentarios=comentario)], [], []), datos())
    assert d.tipo is TipoCaso.E and d.reglas_aplicadas[-1] == regla
    assert "supuesto D del equipo" in d.resumen_escalamiento.motivo


def test_d_comentario_pagado_que_coincide_con_la_gestionadora_es_t2():
    fuentes = F([lista(NIT_A, "001", comentarios="PAGADO 15/06/2023")], [pago(NIT_A, "001")], [])
    assert dictaminar(fuentes, datos())[0].tipo is TipoCaso.T2


def test_e_no_aparece_en_la_lista_se_traslada():
    d, _ = dictaminar(F([lista(NIT_B, "001", pn="ELMER", sn="", pa="YAX", sa="TIUL")], [], []), datos())
    assert d.tipo is TipoCaso.X and d.reglas_aplicadas == ["ID-NO-APARECE"]


def test_f_mismo_nit_otro_nombre_sat_confirma_el_del_correo():
    fuentes = F([lista(NIT_A, "001", pn="ELMER", sn="", pa="YAX", sa="TIUL")], [], [sat(NIT_A)])
    d, _ = dictaminar(fuentes, datos())
    assert d.tipo is TipoCaso.T3 and d.reglas_aplicadas[0] == "ID-NIT-NOMBRE-SAT"


def test_f_mismo_nit_otro_nombre_sat_no_confirma_es_e():
    fuentes = F(
        [lista(NIT_A, "001", pn="ELMER", sn="", pa="YAX", sa="TIUL")],
        [],
        [sat(NIT_A, nombre="ELMER YAX TIUL")],
    )
    d, _ = dictaminar(fuentes, datos())
    assert d.tipo is TipoCaso.E and d.reglas_aplicadas == ["ID-NIT-NOMBRE-CONTRADICTORIO"]


# ------------------------------------------------------------------ identidad con la SAT (h10 #1, #2)


def test_homonimo_si_la_sat_no_coincide_en_dpi_ni_fecha():
    fuentes = F([lista(NIT_B, "001")], [], [sat(NIT_B)])
    d, _ = dictaminar(fuentes, datos(nit_=NIT_A, dpi="3058 41267 0108", fecha="12/03/1990"))
    assert d.tipo is TipoCaso.T1 and d.reglas_aplicadas == ["ID-HOMONIMO"]


def test_misma_persona_con_otro_nit_si_la_sat_coincide():
    fuentes = F([lista(NIT_B, "001")], [pago(NIT_B, "001")], [sat(NIT_B)])
    d, _ = dictaminar(fuentes, datos(nit_=NIT_A, dpi="2471 58302 0101", fecha="1988-07-21"))
    assert d.tipo is TipoCaso.T2 and d.reglas_aplicadas[0] == "ID-OTRO-NIT"


def test_sat_que_coincide_en_uno_solo_es_contradictorio():
    fuentes = F([lista(NIT_B, "001")], [], [sat(NIT_B)])
    d, _ = dictaminar(fuentes, datos(nit_=NIT_A, dpi="2471 58302 0101", fecha="01/01/2000"))
    assert d.tipo is TipoCaso.E and d.reglas_aplicadas == ["ID-SAT-CONTRADICTORIO"]


def test_sat_sin_registro_del_candidato_es_e():
    d, _ = dictaminar(F([lista(NIT_B, "001")], [], []), datos(nit_=NIT_A, dpi="2471 58302 0101"))
    assert d.tipo is TipoCaso.E and d.reglas_aplicadas == ["ID-SAT-SIN-REGISTRO"]


def test_sat_con_estado_fallecido_es_e():
    fuentes = F([lista(NIT_B, "001")], [], [sat(NIT_B, estado="FALLECIDO")])
    d, _ = dictaminar(fuentes, datos(nit_=NIT_A, dpi="3058 41267 0108"))
    assert d.reglas_aplicadas == ["ID-FALLECIDO"]


def test_apellidos_invertidos_no_son_candidato():
    fuentes = F([lista(NIT_B, "001", pa="BATZ", sa="TOJ")], [], [sat(NIT_B)])
    assert dictaminar(fuentes, datos(nit_=NIT_A, dpi="3058 41267 0108"))[0].tipo is TipoCaso.X


def test_cada_regla_del_yaml_tiene_origen_y_fuente():
    reglas = cargar_reglas()
    assert all(r.fuente and r.origen in ("analista", "supuesto_equipo") for r in reglas.values())
    assert {r.supuesto for r in reglas.values() if r.origen == "supuesto_equipo"} == set("ABCDEF")
    probadas = Path(__file__).read_text(encoding="utf-8")
    assert [rid for rid in reglas if f'"{rid}"' not in probadas] == []  # cada regla aparece en una prueba
