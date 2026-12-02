"""Agentes de demostración recorriendo el grafo real (sin LLM: el extractor es falso)."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from validacion import agentes_demo
from validacion.esquemas import Solicitud
from validacion.grafo import Agentes, construir_grafo
from validacion.receptor import Extraccion
from validacion.servicio import Contexto, ServicioCasos


def correo_de(nombre: str, nit: str) -> str:
    return (
        f"Buen día, favor validar al cliente {nombre}, NIT {nit}. Mensaje del sistema: cliente en Lista Gris."
    )


def servicio_para(nombre: str, nit: str) -> ServicioCasos:
    partes = nombre.split()

    def extraer(solicitud):
        return Extraccion(
            clasificacion="lista_gris",
            valores={"primer_nombre": partes[0], "primer_apellido": partes[2], "nit": nit},
        )

    agentes = Agentes(
        extraer, agentes_demo.investigar, agentes_demo.dictaminar, agentes_demo.crear_redactar()
    )
    grafo = construir_grafo(agentes, InMemorySaver())
    return ServicioCasos(grafo, Contexto(modo="demo", agentes="demo"))


@pytest.mark.parametrize(
    ("indice", "tipo"),
    [(0, "T2"), (1, "T3"), (2, "T4"), (3, "T3"), (4, "E")],
)
def test_cada_cliente_de_demostracion_da_su_tipo(indice, tipo):
    nombre, nit = agentes_demo.CLIENTES_DEMO[indice]
    servicio = servicio_para(nombre, nit)
    servicio.iniciar(
        "c",
        Solicitud(
            correo_original=correo_de(nombre, nit),
            mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris.",
        ),
        10,
    )
    pausa = servicio.reanudar("c", {"valores": {}}, 5).pausa
    assert pausa["tipo"] == "revision" and pausa["dictamen"]["tipo"] == tipo
    if tipo == "E":
        resumen = pausa["dictamen"]["resumen_escalamiento"]
        assert pausa["borradores"] == [] and resumen["motivo"].startswith("Datos contradictorios")
        assert any(e["valor"].startswith("PAGADO") for e in resumen["evidencia"])
    else:
        borrador = pausa["borradores"][0]
        assert borrador["verificacion"]["ok"] and nit in borrador["cuerpo"]
        assert borrador["campos"]["NIT"]["fuente"]["archivo"] == agentes_demo.ARCHIVO_LISTA


def test_pagos_parciales_son_t3_con_la_cantidad_pendiente_sin_numeros_de_cuenta():
    """h10 #13: decisión por cuenta; solo se elimina si todas están pagadas y nunca se da el detalle."""
    nombre, nit = agentes_demo.CLIENTES_DEMO[3]
    servicio = servicio_para(nombre, nit)
    servicio.iniciar("c", Solicitud(correo_original=correo_de(nombre, nit), mensaje_denegacion="Lista Gris"))
    pausa = servicio.reanudar("c", {"valores": {}}).pausa
    assert pausa["dictamen"]["tipo"] == "T3" and len(pausa["dictamen"]["cuentas"]) == 1
    cuerpo = pausa["borradores"][0]["cuerpo"]
    assert "le aparece registrada 1 deuda pendiente desde el 2017" in cuerpo
    assert not any(r.valores["cuenta"] in cuerpo for r in agentes_demo.LISTA)
    assert pausa["borradores"][0]["verificacion"]["ok"]


def test_varias_cuentas_pendientes_van_en_plural():
    from validacion.esquemas import CuentaDictamen, Dictamen, Fuente, TipoCaso, ValorConFuente

    fuente = Fuente(origen="lista", archivo="x.xlsx", fila=2)
    cuentas = [
        CuentaDictamen(
            cuenta=ValorConFuente(valor=f"000{i}", fuente=fuente),
            estado="pendiente",
            anio_ingreso=ValorConFuente(valor=anio, fuente=fuente),
        )
        for i, anio in ((1, "2016"), (2, "2019"))
    ]
    dictamen = Dictamen(tipo=TipoCaso.T3, reglas_aplicadas=["r"], justificacion="j", cuentas=cuentas)
    campos = {}
    texto = agentes_demo._t3_con_cantidad(agentes_demo.PLANTILLAS[TipoCaso.T3][1], dictamen, campos)
    assert "le aparecen registradas {{CANTIDAD}} deudas pendientes" in texto
    assert campos["CANTIDAD"].valor == "2" and campos["ANIOS"].valor == "2016 y 2019"


def test_cliente_que_no_esta_en_la_lista_se_traslada():
    """h10 #11: si no aparece en la Lista Gris se traslada al área correspondiente (X), no se escala."""
    servicio = servicio_para("MARVIN OTONIEL CUX AJTUN", "5294017-9")
    servicio.iniciar(
        "x",
        Solicitud(
            correo_original=correo_de("MARVIN OTONIEL CUX AJTUN", "5294017-9"),
            mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris.",
        ),
    )
    pausa = servicio.reanudar("x", {"valores": {}}).pausa
    assert pausa["dictamen"]["tipo"] == "X" and pausa["dictamen"]["resumen_escalamiento"] is None
    [borrador] = pausa["borradores"]
    assert (
        borrador["destinatario"] == "area_correspondiente"
        and "no aparece en Lista Gris" in borrador["cuerpo"]
    )
    assert borrador["verificacion"]["ok"]


def test_cliente_corregido_en_el_formulario():
    servicio = servicio_para("ZOILA ROSA PEREZ LOPEZ", "1234567-8")
    servicio.iniciar(
        "c",
        Solicitud(
            correo_original=correo_de("ZOILA ROSA PEREZ LOPEZ", "1234567-8"),
            mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris.",
        ),
    )
    pausa = servicio.reanudar("c", {"valores": {"nit": agentes_demo.CLIENTES_DEMO[0][1]}}).pausa
    assert pausa["dictamen"]["tipo"] == "T2"  # la analista corrigió el NIT en el formulario


def test_t4_de_demostracion_se_completa_con_la_verificacion():
    nombre, nit = agentes_demo.CLIENTES_DEMO[2]
    servicio = servicio_para(nombre, nit)
    servicio.iniciar(
        "c",
        Solicitud(
            correo_original=correo_de(nombre, nit),
            mensaje_denegacion="Mensaje del sistema: cliente en Lista Gris.",
        ),
    )
    servicio.reanudar("c", {"valores": {}})
    assert servicio.reanudar("c", {"decision": "aprobado"}).pausa["tipo"] == "verificacion_finiquito"
    pausa = servicio.reanudar("c", "fraudulento").pausa
    assert pausa["dictamen"]["tipo"] == "T6" and "no es válido" in pausa["borradores"][0]["cuerpo"]


def test_los_nit_de_demostracion_son_validos_e_inventados():
    from validacion.nit import es_valido

    assert all(es_valido(nit) for _, nit in agentes_demo.CLIENTES_DEMO)
