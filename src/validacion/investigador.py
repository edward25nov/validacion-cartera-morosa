"""Investigador real: junta la evidencia con su fuente, sin decidir y sin LLM.

Sigue el orden de búsqueda de la analista (hoja 3): primero por NIT en la Lista Gris; si no aparece, por
nombre (``nombres.py``, solo candidatos). Consulta el padrón SAT simulado cuando la identidad depende de
él (h10 #1, #2) y la gestionadora **por cuenta** (h10 #13). Lee los comentarios de la lista (h10 #8) y
anota como advertencia, sin decidir, un pago con fecha anterior al ingreso (h10 #14).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime

from validacion.esquemas import Coincidencia, ComentarioLeido, DatosSolicitud, Evidencia, Registro
from validacion.fuentes import Fuentes, buscar_por_cuenta, buscar_por_nit
from validacion.nit import mismo_nit
from validacion.nombres import CANDIDATO, COMPONENTES, Nombre, comparar, normalizar

Investigar = Callable[[DatosSolicitud], Evidencia]

_PRIORIDAD = {"exacta": 0, "parcial": 1}


def nombre_de(registro: Registro) -> Nombre:
    return Nombre.de(**{c: registro.valores.get(c) for c in COMPONENTES})


def nombre_consultado(datos: DatosSolicitud) -> Nombre:
    return Nombre.de(**{c: (v.valor if (v := getattr(datos, c)) else None) for c in COMPONENTES})


def tipo_comentario(texto: str) -> str:
    t = normalizar(texto)
    if t.startswith("PAGADO"):
        return "pagado"
    if "FINIQUITO" in t:
        return "presento_finiquito"
    if "FALLECID" in t:
        return "fallecido"
    if "OTRO NIT" in t:
        return "otro_nit"
    return "otro"


def leer_fecha(texto: str | None) -> date | None:
    """dd/mm/aaaa, dd-mm-aaaa o aaaa-mm-dd; None si no se puede leer (no se adivina)."""
    if not texto:
        return None
    for formato in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto.strip()[:10], formato).date()
        except ValueError:
            continue
    return None


def crear_investigar(fuentes: Fuentes) -> Investigar:
    def investigar(datos: DatosSolicitud) -> Evidencia:
        consultado = nombre_consultado(datos)
        por_nit = buscar_por_nit(fuentes.lista, datos.nit.valor) if datos.nit else []
        coincidencias: list[Coincidencia] = []
        sat: Registro | None = None
        if por_nit:
            relevantes = por_nit
            for r in por_nit:
                nivel, detalle = comparar(nombre_de(r), consultado)
                coincidencias.append(Coincidencia(registro=r, nivel=nivel, detalle=detalle))
            if not any(c.nivel in CANDIDATO for c in coincidencias):  # mismo NIT, otro nombre: la SAT aclara
                sat = _primero(buscar_por_nit(fuentes.sat, datos.nit.valor))
        else:
            for r in fuentes.lista:
                nivel, detalle = comparar(nombre_de(r), consultado)
                if nivel in CANDIDATO:
                    coincidencias.append(Coincidencia(registro=r, nivel=nivel, detalle=detalle))
            coincidencias.sort(key=lambda c: _PRIORIDAD[c.nivel])
            relevantes = []
            if coincidencias:  # el mejor candidato (exacta antes que parcial) y todas sus cuentas
                nit_candidato = coincidencias[0].registro.valores.get("nit")
                relevantes = [r for r in fuentes.lista if mismo_nit(r.valores.get("nit"), nit_candidato)]
                sat = _primero(buscar_por_nit(fuentes.sat, nit_candidato))
        pagos = [p for r in relevantes for p in buscar_por_cuenta(fuentes.gestionadora, r.valores["cuenta"])]
        comentarios = [
            ComentarioLeido(
                texto=r.valores["comentarios"],
                tipo=tipo_comentario(r.valores["comentarios"]),
                fuente=r.fuente.model_copy(update={"columna": "comentarios"}),
            )
            for r in relevantes
            if r.valores.get("comentarios")
        ]
        return Evidencia(
            registros_lista=por_nit,
            pagos=pagos,
            coincidencias_nombre=coincidencias,
            sat=sat,
            comentarios=comentarios,
            advertencias=_advertencias(relevantes, pagos),
        )

    return investigar


def _primero(registros: list[Registro]) -> Registro | None:
    return registros[0] if registros else None


def _advertencias(lista: list[Registro], pagos: list[Registro]) -> list[str]:
    """h10 #14: «sería un buen control». Se muestra a la analista, no decide."""
    from validacion.fuentes import normalizar_cuenta

    ingreso = {
        normalizar_cuenta(r.valores["cuenta"]): leer_fecha(r.valores.get("fecha_ingreso")) for r in lista
    }
    avisos = []
    for p in pagos:
        pago = leer_fecha(p.valores.get("fecha_pago"))
        entrada = ingreso.get(normalizar_cuenta(p.valores.get("cuenta")))
        if pago and entrada and pago < entrada:
            avisos.append(
                f"ADV-FECHA-PAGO: la fecha de pago ({pago:%d/%m/%Y}) es anterior al ingreso a la lista "
                f"({entrada:%d/%m/%Y}) en {p.fuente.archivo}, fila {p.fuente.fila}"
            )
    return avisos
