"""Bitácora en MLflow: spans de las piezas propias, etiquetas por tramo y métricas por caso (D19).

- ``activar()`` conecta con MLflow (``MLFLOW_TRACKING_URI`` y ``MLFLOW_EXPERIMENTO``). Sin activar,
  ``traza`` no hace nada y MLflow ni se importa: las pruebas unitarias no escriben nada.
- ``traza`` envuelve una función en un span con sus entradas, salidas y atributos.
- ``callbacks()`` da el tracer de LangChain/LangGraph (``TracerConPausas``) que ``ServicioCasos`` pasa en
  cada ``invoke``: un span por nodo y por llamada al modelo (con tokens), y las pausas para la analista
  quedan en OK con ``interrupcion=True``, no en ERROR. Reemplaza a ``mlflow.langchain.autolog()``.
- ``metricas_del_caso`` calcula, desde el estado final del grafo, lo que se compara contra la línea
  base: el tiempo total de la analista en las tres interrupciones, con su desglose.
"""

from __future__ import annotations

import dataclasses
import functools
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel

from validacion.esquemas import REGLA_OVERRIDE, EstadoCaso, TipoCaso, dictamen_vigente, revision_vigente

Modo = Literal["evaluacion", "demo", "operacion"]
TipoSpan = Literal["CHAIN", "TOOL", "RETRIEVER", "PARSER", "AGENT", "LLM", "UNKNOWN"]

_estado: dict[str, Any] = {"activa": False, "experimento_id": None, "langchain": False, "tracer": None}


def activa() -> bool:
    return _estado["activa"]


def activar(
    tracking_uri: str | None = None,
    experimento: str | None = None,
    langchain: bool = True,
    artefactos: str | Path | None = None,
) -> bool:
    """Conecta con MLflow. Devuelve False (y no hace nada) si no hay tracking URI.

    ``langchain``: registrar los spans de LangGraph y de las llamadas al modelo con ``TracerConPausas``
    (por callbacks, ver ``callbacks()``). Los scripts que solo leen la bitácora lo apagan.

    ``artefactos``: carpeta para los artefactos de un experimento nuevo. Con un backend sqlite local
    (pruebas) MLflow los dejaría en ./mlruns; con el servidor del compose no hace falta.
    """
    uri = tracking_uri or os.getenv("MLFLOW_TRACKING_URI")
    if not uri:
        return False
    import mlflow

    mlflow.set_tracking_uri(uri)
    nombre = experimento or os.getenv("MLFLOW_EXPERIMENTO") or "validacion-cartera-morosa"
    if artefactos is not None and mlflow.get_experiment_by_name(nombre) is None:
        mlflow.create_experiment(nombre, artifact_location=Path(artefactos).resolve().as_uri())
    exp = mlflow.set_experiment(nombre)
    _estado["experimento_id"] = exp.experiment_id
    mlflow.tracing.enable()
    # Sin mlflow.langchain.autolog(): su tracer marca cada pausa (GraphInterrupt) como ERROR, y con los dos
    # activos cada span saldría duplicado. El tracer propio va por callbacks en cada invoke del grafo.
    _estado["langchain"] = langchain
    _estado["activa"] = True
    return True


def desactivar() -> None:
    _estado["activa"] = False
    _estado["experimento_id"] = None
    _estado["langchain"] = False


def callbacks() -> list[Any]:
    """Callbacks para ``grafo.invoke(..., config={"callbacks": ...})``: vacío si la bitácora está apagada.

    Los callbacks de LangChain se propagan a los runnables hijos (nodos y llamadas al modelo dentro de
    ellos), así que cada llamada a Claude queda como span CHAT_MODEL con sus tokens bajo su nodo.
    """
    if not (activa() and _estado["langchain"]):
        return []
    if _estado["tracer"] is None:
        _estado["tracer"] = _crear_tracer()
    return [_estado["tracer"]]


def _valores_pausa(error: BaseException) -> Any:
    """Las cargas útiles de las ``Interrupt`` de una pausa (lo que ve la analista)."""
    interrupciones = error.args[0] if error.args else ()
    try:
        return serializable([getattr(i, "value", i) for i in interrupciones])
    except TypeError:
        return serializable(interrupciones)


def _crear_tracer() -> Any:
    """``MlflowLangchainTracer`` que cierra en OK los spans de una pausa de LangGraph.

    ``interrupt()`` lanza ``GraphInterrupt`` (subclase de ``GraphBubbleUp``) y LangGraph avisa a los
    callbacks con ``on_chain_error`` aunque no es un error: así pausa. El tracer original lo registra
    como excepción y cierra el span en ERROR. Aquí, ante un ``GraphBubbleUp``, el span se cierra en OK con
    ``interrupcion=True`` y la carga de la pausa como salida; cualquier otra excepción sigue siendo ERROR.

    Riesgo declarado (D19): usa ``_get_span_by_run_id`` y ``_end_span``, métodos privados de MLflow. La
    versión está fijada (mlflow==3.17.2) y las pruebas de integración fallan si cambian.
    """
    from langgraph.errors import GraphBubbleUp
    from mlflow.langchain.langchain_tracer import MlflowLangchainTracer

    class TracerConPausas(MlflowLangchainTracer):
        def on_chain_error(self, error, *, inputs=None, run_id, **kwargs):
            if isinstance(error, GraphBubbleUp):
                try:
                    span = self._get_span_by_run_id(run_id)
                except Exception:  # noqa: BLE001 - sin span propio: lo resuelve el tracer original
                    span = None
                if span is not None:
                    if inputs:
                        span.set_inputs(inputs)
                    span.set_attribute("interrupcion", True)
                    self._end_span(run_id, span, outputs={"pausa": _valores_pausa(error)})
                    return
            super().on_chain_error(error, inputs=inputs, run_id=run_id, **kwargs)

    return TracerConPausas()


def experimento_id() -> str | None:
    return _estado["experimento_id"]


def trazas_del_caso(caso_id: str) -> list[Any]:
    """Todas las trazas de un caso (una por tramo), de la más antigua a la más reciente."""
    import mlflow

    if hasattr(mlflow, "flush_trace_async_logging"):
        mlflow.flush_trace_async_logging()
    trazas = mlflow.search_traces(
        locations=[experimento_id()],
        filter_string=f"tags.caso_id = '{caso_id}'",
        return_type="list",
    )
    return sorted(trazas, key=lambda t: t.info.request_time)


def serializable(valor: Any) -> Any:
    if isinstance(valor, BaseModel):
        return valor.model_dump(mode="json")
    if dataclasses.is_dataclass(valor) and not isinstance(valor, type):
        return serializable(dataclasses.asdict(valor))
    if isinstance(valor, dict):
        return {str(k): serializable(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple, set, frozenset)):
        return [serializable(v) for v in valor]
    if valor is None or isinstance(valor, (str, int, float, bool)):
        return valor
    return str(valor)


def traza(
    nombre: str | None = None,
    tipo: TipoSpan = "UNKNOWN",
    atributos: Callable[[Any], dict[str, Any]] | None = None,
):
    """Span de MLflow alrededor de la función, solo si la bitácora está activa."""

    def decorador(fn):
        @functools.wraps(fn)
        def envuelta(*args, **kwargs):
            if not activa():
                return fn(*args, **kwargs)
            import mlflow
            from langgraph.errors import GraphInterrupt

            pausa: GraphInterrupt | None = None
            with mlflow.start_span(name=nombre or fn.__name__, span_type=tipo) as span:
                span.set_inputs({"args": serializable(args), "kwargs": serializable(kwargs)})
                try:
                    resultado = fn(*args, **kwargs)
                except GraphInterrupt as interrupcion:
                    # Una pausa para la analista no es un error: se registra y se deja seguir.
                    pausa = interrupcion
                    span.set_attributes({"interrupcion": True})
                    span.set_outputs({"pausa": serializable([i.value for i in interrupcion.args[0]])})
                else:
                    span.set_outputs(serializable(resultado))
                    if atributos:
                        span.set_attributes(serializable(atributos(resultado)))
            if pausa is not None:
                raise pausa
            return resultado

        return envuelta

    return decorador


# ---------------------------------------------------------------- precios


@dataclasses.dataclass(frozen=True)
class Precios:
    """Precios por millón de tokens, por proveedor y modelo (configs/precios.yaml)."""

    proveedores: dict[str, dict[str, dict[str, float]]]
    fecha_consulta: str | None = None
    fuentes: dict[str, str] | None = None

    @classmethod
    def leer(cls, ruta: str | Path) -> Precios:
        datos = yaml.safe_load(Path(ruta).read_text(encoding="utf-8")) or {}
        return cls(datos.get("proveedores") or {}, datos.get("fecha_consulta"), datos.get("fuentes"))

    def costo(
        self, proveedor: str | None, modelo: str | None, tokens_entrada: int, tokens_salida: int
    ) -> float | None:
        """Costo en USD, o None si ese proveedor y modelo no tienen precio registrado."""
        precio = self.proveedores.get(proveedor or "", {}).get(modelo or "")
        if not precio:
            return None
        entrada = tokens_entrada * precio["entrada_usd_por_millon"]
        salida = tokens_salida * precio["salida_usd_por_millon"]
        return (entrada + salida) / 1_000_000


# ---------------------------------------------------------------- métricas del caso


def caso_terminado(estado: EstadoCaso, interrupcion_pendiente: bool) -> bool:
    return not interrupcion_pendiente and bool(estado.get("revisiones"))


def metricas_del_caso(estado: EstadoCaso) -> tuple[dict[str, float], dict[str, str]]:
    """Métricas y parámetros del caso para el run de MLflow (y para el script de evaluación)."""
    tiempos = estado.get("tiempos") or []

    def minutos(interrupcion: str | None = None) -> float:
        return sum(t.segundos for t in tiempos if interrupcion is None or t.interrupcion == interrupcion) / 60

    revisiones = estado.get("revisiones") or []
    borradores = estado.get("borradores") or []
    revisadas = {r.ronda_borradores for r in revisiones if r.ronda_borradores is not None}
    borradores_revisados = [b for b in borradores if b.ronda in revisadas]
    editados = sum(len(r.editados) for r in revisiones)
    eventos = estado.get("eventos") or []
    correcciones = sum(1 for e in eventos if e.resumen.startswith("la analista corrigió"))
    dictamenes = estado.get("dictamenes") or []

    metricas = {
        "minutos_analista_total": minutos(),
        "minutos_ingreso": minutos("ingreso"),
        "minutos_confirmacion": minutos("confirmar_entrada"),
        "minutos_revision_total": minutos("revision"),
        "minutos_verificacion": minutos("verificacion"),
        "n_revisiones": len(revisiones),
        "n_correcciones_entrada": correcciones,
        "borradores_revisados": len(borradores_revisados),
        "borradores_editados": editados,
        "borradores_sin_cambios": len(borradores_revisados) - editados,
        "respaldos_plantilla": sum(1 for b in borradores if b.origen == "plantilla_pura"),
        "reclasificaciones": sum(1 for r in revisiones if r.decision == "reclasificado"),
        # Disponibilidad del LLM: 1 si la extracción falló y la analista capturó a mano.
        "extraccion_fallida": int(bool(estado.get("entrada") and estado["entrada"].extraccion_fallida)),
    }
    vigente = dictamen_vigente(estado)
    ultima = revision_vigente(estado)
    entrada = estado.get("entrada")
    parametros = {
        "caso_id": estado.get("caso_id", ""),
        "decision_entrada": entrada.decision if entrada else "",
        "tipo_final": _tipo_final(estado, vigente.tipo if vigente else None),
        "historial_tipos": "→".join(d.tipo.value for d in dictamenes),
        # Para el reporte por tipo: T4 separado en T4-finiquito y T4-fraude.
        "tipo_reporte": "→".join(_etiqueta_tipo(d) for d in dictamenes),
        "decision_revision": ultima.decision if ultima else "",
        # «pedido de datos» se reporta junto, pero con su origen (D27): el Receptor antes de investigar o el
        # Dictaminador (P) después. No es un tipo de dictamen T1–T6.
        "pedido_datos": _pedido_datos(estado, vigente),
        "motivo_verificacion": next((d.motivo_verificacion for d in dictamenes if d.motivo_verificacion), "")
        or "",
        "origen_reglas": _origen_reglas(vigente),
    }
    return metricas, parametros


def _etiqueta_tipo(d) -> str:
    """T4 se separa según qué se verifica: el finiquito presentado o la cuenta con estatus Fraude."""
    return f"T4-{d.motivo_verificacion}" if d.tipo is TipoCaso.T4 and d.motivo_verificacion else d.tipo.value


def _pedido_datos(estado: EstadoCaso, vigente) -> str:
    entrada = estado.get("entrada")
    if entrada is not None and entrada.decision == "pedir_dato":
        return "receptor"
    if vigente is not None and vigente.tipo is TipoCaso.P:
        return "dictaminador"
    return ""


def _origen_reglas(vigente) -> str:
    """analista | supuesto_equipo | override, según las reglas del dictamen vigente (D27)."""
    if vigente is None:
        return ""
    if REGLA_OVERRIDE in vigente.reglas_aplicadas:
        return "override"
    return "supuesto_equipo" if vigente.supuestos else "analista"


def _tipo_final(estado: EstadoCaso, tipo: TipoCaso | None) -> str:
    entrada = estado.get("entrada")
    if entrada is not None and entrada.decision != "valida":
        return {"trasladar": "X", "fuera_de_tarea": "X", "pedir_dato": "pedir_dato"}[entrada.decision]
    return tipo.value if tipo else ""
