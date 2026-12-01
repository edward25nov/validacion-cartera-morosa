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
    [(0, "T2"), (1, "T3"), (2, "T4"), (3, "E")],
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
        assert pausa["borradores"] == [] and resumen["motivo"].startswith("Pagos parciales: 1 de 2")
        assert len([e for e in resumen["evidencia"] if e["fuente"]["columna"] == "cuenta"]) == 2
    else:
        borrador = pausa["borradores"][0]
        assert borrador["verificacion"]["ok"] and nit in borrador["cuerpo"]
        assert borrador["campos"]["NIT"]["fuente"]["archivo"] == agentes_demo.ARCHIVO_LISTA


def test_cliente_que_no_esta_en_la_lista_se_escala():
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
