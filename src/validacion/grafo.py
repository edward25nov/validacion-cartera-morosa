"""Flujo de agentes con LangGraph: nodos, gobernanza, interrupciones y rutas.

Cuatro agentes (Receptor, Investigador, Dictaminador, Redactor) y tres intervenciones de la analista:

- #0 ``confirmar_entrada``: confirma o corrige los datos extraídos del correo.
- #1 ``revision``: aprueba, corrige, descarta o reclasifica.
- #2 ``espera_verificacion``: ingresa el resultado de la verificación de un finiquito (T4), días después.

La lógica de cada agente se inyecta (``Agentes``); este módulo solo fija qué recibe cada uno, qué
puede escribir y por dónde sigue el caso. Gobernanza: cada nodo declara las claves del estado que
puede escribir (``PERMISOS``); si devuelve otra, el nodo falla con ``ViolacionGobernanza``. El
Dictaminador y el Investigador nunca reciben el texto del correo, solo datos verificados.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from validacion import esquemas
from validacion.bitacora import traza
from validacion.esquemas import (
    REGLA_OVERRIDE,
    RESULTADOS_VERIFICACION,
    Borrador,
    DatosSolicitud,
    Dictamen,
    EstadoCaso,
    Evento,
    Evidencia,
    ResultadoReceptor,
    ResumenEscalamiento,
    Revision,
    TiempoAnalista,
    TipoCaso,
    dictamen_vigente,
    revision_vigente,
    ultima_ronda,
)
from validacion.receptor import ConfirmacionEntrada, Extractor, aplicar_confirmacion, procesar
from validacion.vision import CapturaInvalida, cargar_captura_verificada

# ---------------------------------------------------------------- agentes inyectables

Investigar = Callable[[DatosSolicitud], Evidencia]
Dictaminar = Callable[[DatosSolicitud, Evidencia, str | None], Dictamen]
Redactar = Callable[[Dictamen | None, ResultadoReceptor, Evidencia | None], list[Borrador]]


@dataclass(frozen=True)
class Agentes:
    extraer: Extractor  # Receptor: Claude con salida estructurada
    investigar: Investigar  # Investigador: fuentes, nombres y SAT simulado (sin LLM)
    dictaminar: Dictaminar  # Dictaminador: motor de reglas (sin LLM)
    redactar: Redactar  # Redactor: plantillas + ajuste de redacción con respaldo
    leer_captura: Any = None  # Receptor: visión sobre la captura del mensaje de denegación (D24)


# ---------------------------------------------------------------- gobernanza

PERMISOS: dict[str, frozenset[str]] = {
    "receptor": frozenset({"entrada"}),
    "confirmar_entrada": frozenset({"entrada", "tiempos"}),
    "investigador": frozenset({"evidencia"}),
    "dictaminador": frozenset({"dictamenes"}),
    "reclasificacion": frozenset({"dictamenes"}),
    "redactor": frozenset({"borradores"}),
    "revision": frozenset({"revisiones", "tiempos"}),
    "espera_verificacion": frozenset({"verificacion_finiquito", "tiempos"}),
}
COMUNES = frozenset({"eventos"})
AGENTES_IA = frozenset(
    {"receptor", "investigador", "dictaminador", "redactor"}
)  # la bitácora resumida la escriben todos


class ViolacionGobernanza(RuntimeError):
    pass


def _ahora() -> datetime:
    return datetime.now(UTC)


def gobernado(
    nombre: str, fn: Callable[[EstadoCaso], dict[str, Any]]
) -> Callable[[EstadoCaso], dict[str, Any]]:
    permitidas = PERMISOS[nombre] | COMUNES

    def nodo(estado: EstadoCaso) -> dict[str, Any]:
        salida = dict(fn(estado) or {})
        ajenas = set(salida) - permitidas
        if ajenas:
            raise ViolacionGobernanza(f"El nodo «{nombre}» intentó escribir {sorted(ajenas)}")
        escritas = sorted(set(salida) - COMUNES)
        eventos = [Evento(nodo=nombre, hora=_ahora(), resumen=f"escribió {', '.join(escritas) or 'nada'}")]
        salida["eventos"] = eventos + list(salida.get("eventos", []))
        return salida

    nodo.__name__ = nombre
    tipo = "AGENT" if nombre in AGENTES_IA else "CHAIN"
    return traza(nombre, tipo)(nodo)


# ---------------------------------------------------------------- utilidades de estado


def borradores_vigentes(estado: EstadoCaso) -> list[Borrador]:
    """Borradores que corresponden al paso actual (no los de una ronda anterior del caso)."""
    entrada = estado.get("entrada")
    if entrada is None or entrada.decision == "fuera_de_tarea":
        return []
    if entrada.decision == "valida":
        vigente = dictamen_vigente(estado)
        if vigente is None or vigente.tipo is TipoCaso.E:
            return []
    ronda = ultima_ronda(estado)
    return [b for b in estado.get("borradores") or [] if b.ronda == ronda] if ronda else []


def _json(modelo: Any) -> Any:
    return None if modelo is None else modelo.model_dump(mode="json")


CLAVES_SOBRE = frozenset({"respuesta", "segundos_pantalla"})


def desempacar(valor: Any) -> tuple[Any, float]:
    """La UI envía ``{"respuesta": ..., "segundos_pantalla": s}``; sin sobre, el tiempo es 0."""
    if isinstance(valor, dict) and set(valor) == CLAVES_SOBRE:
        return valor["respuesta"], float(valor["segundos_pantalla"] or 0)
    return valor, 0.0


def preguntar(pregunta: dict[str, Any], validar: Callable[[Any], Any]) -> tuple[Any, float]:
    """Interrumpe hasta recibir una respuesta válida; devuelve el valor y los segundos de pantalla.

    LangGraph guarda la respuesta de cada ``interrupt()``: si el nodo fallara con una respuesta
    inválida, al reenviar volvería a leer la misma y el caso quedaría trabado. Por eso, ante una
    respuesta inválida se vuelve a preguntar con el error en la carga útil (campo ``error``). Los
    segundos de todos los intentos se suman: también son tiempo de la analista.
    """
    carga = pregunta
    segundos = 0.0
    while True:
        respuesta, s = desempacar(interrupt(carga))
        segundos += s
        try:
            return validar(respuesta), segundos
        except ValueError as error:  # incluye ValidationError de Pydantic
            carga = {**pregunta, "error": str(error)}


def _tiempo(interrupcion: str, segundos: float) -> list[TiempoAnalista]:
    return [TiempoAnalista(interrupcion=interrupcion, segundos=segundos, hora=_ahora())]


# ---------------------------------------------------------------- construcción


def construir_grafo(agentes: Agentes, checkpointer: BaseCheckpointSaver | None = None):
    def receptor(estado: EstadoCaso) -> dict[str, Any]:
        solicitud = estado["solicitud"]
        lectura, aviso = None, None
        if solicitud.captura_ruta:
            try:
                datos = cargar_captura_verificada(solicitud.captura_ruta, solicitud.captura_sha256)
            except CapturaInvalida as error:
                aviso = str(error)
            else:
                if agentes.leer_captura is None:
                    aviso = "La lectura de capturas no está disponible"
                else:
                    lectura = agentes.leer_captura(datos)
                    if lectura is None:
                        aviso = "El modelo no pudo leer la captura"
        return {"entrada": procesar(solicitud, agentes.extraer, lectura, aviso)}

    def confirmar_entrada(estado: EstadoCaso) -> dict[str, Any]:
        entrada = estado["entrada"]
        (nueva, cambios), segundos = preguntar(
            {
                "tipo": "confirmar_entrada",
                "caso_id": estado.get("caso_id"),
                "correo": estado["solicitud"].correo_original,
                "entrada": _json(entrada),
            },
            lambda r: aplicar_confirmacion(entrada, ConfirmacionEntrada.model_validate(r or {})),
        )
        eventos = [
            Evento(
                nodo="confirmar_entrada",
                hora=_ahora(),
                resumen=f"la analista corrigió {c.campo}: «{c.antes or ''}» → «{c.despues or ''}»",
            )
            for c in cambios
        ]
        if nueva.decision != entrada.decision:
            eventos.append(
                Evento(
                    nodo="confirmar_entrada",
                    hora=_ahora(),
                    resumen=f"decisión de entrada: {entrada.decision} → {nueva.decision}",
                )
            )
        return {"entrada": nueva, "eventos": eventos, "tiempos": _tiempo("confirmar_entrada", segundos)}

    def investigador(estado: EstadoCaso) -> dict[str, Any]:
        evidencia = agentes.investigar(estado["entrada"].datos)
        finiquito = estado["solicitud"].finiquito  # dato estructurado del formulario, no el texto del correo
        if finiquito is not None and evidencia.finiquito is None:
            evidencia = evidencia.model_copy(update={"finiquito": finiquito})
        return {"evidencia": evidencia}

    def dictaminador(estado: EstadoCaso) -> dict[str, Any]:
        dictamen = agentes.dictaminar(
            estado["entrada"].datos, estado["evidencia"], estado.get("verificacion_finiquito")
        )
        return {"dictamenes": [dictamen]}

    def reclasificacion(estado: EstadoCaso) -> dict[str, Any]:
        revision = revision_vigente(estado)
        assert revision is not None
        tipo = revision.tipo_corregido
        assert tipo is not None  # lo garantiza Revision
        motivo = f"Reclasificado por la analista{': ' + revision.comentario if revision.comentario else ''}"
        resumen = ResumenEscalamiento(motivo=motivo, reglas=[REGLA_OVERRIDE]) if tipo is TipoCaso.E else None
        dictamen = Dictamen(
            tipo=tipo,
            reglas_aplicadas=[REGLA_OVERRIDE],
            justificacion=motivo,
            resumen_escalamiento=resumen,
            motivo_verificacion="finiquito" if tipo is TipoCaso.T4 else None,
        )
        return {"dictamenes": [dictamen]}

    def redactor(estado: EstadoCaso) -> dict[str, Any]:
        entrada = estado["entrada"]
        dictamen = dictamen_vigente(estado) if entrada.decision == "valida" else None
        evidencia = estado.get("evidencia") if entrada.decision == "valida" else None
        ronda = ultima_ronda(estado) + 1
        borradores = [
            b.model_copy(update={"ronda": ronda}) for b in agentes.redactar(dictamen, entrada, evidencia)
        ]
        return {"borradores": borradores}

    def revision(estado: EstadoCaso) -> dict[str, Any]:
        borradores = borradores_vigentes(estado)
        vigente = dictamen_vigente(estado) if estado["entrada"].decision == "valida" else None

        def validar(respuesta: Any) -> Revision:
            rev = Revision.model_validate(respuesta)
            if rev.decision == "reclasificado" and estado["entrada"].decision != "valida":
                # Sin investigación no hay evidencia para redactar: la clasificación de la entrada
                # se corrige en la confirmación (interrupción #0), no aquí.
                raise ValueError(
                    "Solo se reclasifica un caso con entrada «valida»; "
                    "corrige la decisión al confirmar la entrada"
                )
            fuera = [i for i in rev.textos_finales if not 0 <= i < len(borradores)]
            if fuera:
                raise ValueError(f"textos_finales apunta a borradores que no existen: {fuera}")
            return rev

        rev, segundos = preguntar(
            {
                "tipo": "revision",
                "caso_id": estado.get("caso_id"),
                "entrada": _json(estado["entrada"]),
                "dictamen": _json(vigente),
                "borradores": [_json(b) for b in borradores],
            },
            validar,
        )
        editados = sorted(
            i for i, texto in rev.textos_finales.items() if texto.strip() != borradores[i].cuerpo.strip()
        )
        ronda = borradores[0].ronda if borradores else None
        return {
            "revisiones": [rev.model_copy(update={"editados": editados, "ronda_borradores": ronda})],
            "tiempos": _tiempo("revision", segundos),
        }

    def espera_verificacion(estado: EstadoCaso) -> dict[str, Any]:
        vigente = dictamen_vigente(estado)
        aceptados = RESULTADOS_VERIFICACION[(vigente.motivo_verificacion if vigente else None) or "finiquito"]

        def validar(respuesta: Any) -> str:
            # Lo que se acepta depende de qué se verifica (motivo_verificacion), no de la regla aplicada.
            if respuesta not in aceptados:
                raise ValueError(
                    f"Resultado de verificación inválido: {respuesta!r} ({' o '.join(aceptados)})"
                )
            return respuesta

        resultado, segundos = preguntar(
            {
                "tipo": "verificacion_finiquito",
                "caso_id": estado.get("caso_id"),
                "dictamen": _json(dictamen_vigente(estado)),
            },
            validar,
        )
        return {"verificacion_finiquito": resultado, "tiempos": _tiempo("verificacion", segundos)}

    # -------------------------------------------------------- rutas

    def tras_confirmar(estado: EstadoCaso) -> Literal["investigador", "redactor", "revision"]:
        decision = estado["entrada"].decision
        if decision == "valida":
            return "investigador"
        if decision == "fuera_de_tarea":
            return "revision"
        return "redactor"  # pedir_dato o trasladar

    def tras_dictamen(estado: EstadoCaso) -> Literal["redactor", "revision"]:
        vigente = dictamen_vigente(estado)
        return "revision" if vigente is not None and vigente.tipo is TipoCaso.E else "redactor"

    def tras_revision(estado: EstadoCaso) -> Literal["reclasificacion", "espera_verificacion", "__end__"]:
        rev = revision_vigente(estado)
        assert rev is not None
        if rev.decision == "reclasificado":
            return "reclasificacion"
        vigente = dictamen_vigente(estado)
        if (
            rev.decision in ("aprobado", "corregido")
            and estado["entrada"].decision == "valida"
            and vigente is not None
            and vigente.tipo is TipoCaso.T4
            and estado.get("verificacion_finiquito") is None
        ):
            return "espera_verificacion"
        return END

    g = StateGraph(EstadoCaso)
    for nombre, fn in [
        ("receptor", receptor),
        ("confirmar_entrada", confirmar_entrada),
        ("investigador", investigador),
        ("dictaminador", dictaminador),
        ("reclasificacion", reclasificacion),
        ("redactor", redactor),
        ("revision", revision),
        ("espera_verificacion", espera_verificacion),
    ]:
        g.add_node(nombre, gobernado(nombre, fn))

    g.add_edge(START, "receptor")
    g.add_edge("receptor", "confirmar_entrada")
    g.add_conditional_edges("confirmar_entrada", tras_confirmar, ["investigador", "redactor", "revision"])
    g.add_edge("investigador", "dictaminador")
    g.add_conditional_edges("dictaminador", tras_dictamen, ["redactor", "revision"])
    g.add_conditional_edges("reclasificacion", tras_dictamen, ["redactor", "revision"])
    g.add_edge("redactor", "revision")
    g.add_conditional_edges("revision", tras_revision, ["reclasificacion", "espera_verificacion", END])
    g.add_edge("espera_verificacion", "dictaminador")
    return g.compile(checkpointer=checkpointer)


def tipos_del_estado() -> list[type]:
    """Clases que el checkpointer puede reconstruir: solo los modelos propios del estado."""
    return [
        obj
        for obj in vars(esquemas).values()
        if isinstance(obj, type)
        and obj.__module__ == esquemas.__name__
        and (issubclass(obj, esquemas.Modelo) or obj is esquemas.TipoCaso)
    ]


def checkpointer_sqlite(ruta: str | Path) -> SqliteSaver:
    """Checkpointer en archivo: el caso sobrevive reinicios (el T4 se retoma días después).

    La deserialización se limita a los tipos seguros de LangGraph más los modelos del estado:
    un archivo de checkpoints alterado no puede hacer que se importe y ejecute otra clase.
    """
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    serde = JsonPlusSerializer(allowed_msgpack_modules=tipos_del_estado())
    return SqliteSaver(sqlite3.connect(str(ruta), check_same_thread=False), serde=serde)
