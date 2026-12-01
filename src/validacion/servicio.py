"""Capa que invoca el grafo: una traza de MLflow por tramo y un run por caso terminado (D19).

La UI y el script de evaluación usan esta capa, no el grafo directamente. Aquí se miden la latencia
del sistema y se ponen las etiquetas de cada tramo; los nodos no saben nada de MLflow, así la
gobernanza del grafo no cambia.

Un caso son varias trazas (una por invocación o reanudación), unidas por la etiqueta ``caso_id``.
Cuando el caso termina se registra un run «caso <id>» con las métricas de ``metricas_del_caso``.
Un caso que nunca termina (p. ej. un T4 sin verificación) no tiene run: el script de evaluación lo
reporta como «abierto» a partir de sus trazas.
"""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from langgraph.types import Command

from validacion import bitacora
from validacion.bitacora import Modo, Precios, metricas_del_caso
from validacion.esquemas import Solicitud, TiempoAnalista, dictamen_vigente, revision_vigente
from validacion.modelo import ConfigLLM

log = logging.getLogger(__name__)

# El caso_id es el thread del checkpointer y va en filtros de MLflow: solo caracteres seguros.
_CASO_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def validar_caso_id(caso_id: str) -> str:
    if not isinstance(caso_id, str) or not _CASO_ID.match(caso_id):
        raise ValueError(f"caso_id inválido {caso_id!r}: usa letras, dígitos, «-» o «_» (máx. 64)")
    return caso_id


TRAMO_POR_INTERRUPCION = {
    "confirmar_entrada": "confirmacion",
    "revision": "revision",
    "verificacion_finiquito": "verificacion",
}


@dataclass(frozen=True)
class Contexto:
    modo: Modo = "operacion"
    operador: str = "equipo"  # «analista» para las corridas de Jocelyn
    modelo: str | None = None  # id de Anthropic (claude-haiku-5-5), igual con cualquier proveedor
    proveedor: str | None = None  # anthropic | openrouter, ya resuelto
    proveedor_inferencia: str | None = None  # con OpenRouter: el proveedor fijo del modelo (D6)
    agentes: Literal["real", "demo"] = "real"
    version: str = os.getenv("GIT_SHA", "").strip() or "local"  # vacío también cae a «local»

    def __post_init__(self) -> None:
        # Salvaguarda: una corrida con agentes de demostración nunca entra a evaluación ni operación,
        # así sus cifras no se mezclan con las del impacto medido.
        if self.agentes == "demo" and self.modo != "demo":
            raise ValueError("Con agentes de demostración el modo debe ser «demo»")

    @classmethod
    def desde_config(
        cls,
        config: ConfigLLM,
        modo: Modo = "operacion",
        operador: str = "equipo",
        agentes: Literal["real", "demo"] = "real",
    ) -> Contexto:
        if agentes == "demo":
            modo = "demo"
        inferencia = None
        if config.proveedor == "openrouter":
            from validacion.modelo import id_openrouter, proveedor_inferencia

            forzado = config.openrouter_proveedor
            inferencia = proveedor_inferencia(id_openrouter(config.modelo), forzado=forzado)
        return cls(
            modo=modo,
            operador=operador,
            modelo=config.modelo,
            proveedor=config.proveedor,
            proveedor_inferencia=inferencia,
            agentes=agentes,
        )


@dataclass(frozen=True)
class Paso:
    """Resultado de un tramo: la interrupción pendiente (o None si el caso terminó)."""

    pausa: dict[str, Any] | None
    latencia_seg: float
    trace_id: str | None
    run_registrado: bool | None = None  # None: el caso sigue abierto o la bitácora está apagada


class ServicioCasos:
    def __init__(
        self,
        grafo,
        contexto: Contexto | None = None,
        precios: Precios | None = None,
        canal: str | None = None,
    ):
        self.grafo = grafo
        self.contexto = contexto or Contexto()
        self.precios = precios
        # Quién pidió el tramo (ui | api). Es del tramo, no del caso: un caso puede iniciarse por la
        # API y seguir en la interfaz. Va solo en la traza, no en el contexto guardado.
        self.canal = canal

    def _cfg(self, caso_id: str) -> dict:
        return {"configurable": {"thread_id": caso_id}}

    def _cfg_invocacion(self, caso_id: str) -> dict:
        """Como ``_cfg`` más el tracer de la bitácora (spans de nodos y del modelo, pausas en OK)."""
        cfg = self._cfg(caso_id)
        tracer = bitacora.callbacks()
        return {**cfg, "callbacks": tracer} if tracer else cfg

    def interrupcion_pendiente(self, caso_id: str) -> tuple[str, dict[str, Any]] | None:
        """(id, carga útil) de la interrupción pendiente. Cada reenvío por respuesta inválida es una
        interrupción nueva con otro id: la UI lo usa para su cronómetro de pantalla."""
        estado = self.grafo.get_state(self._cfg(caso_id))
        for tarea in estado.tasks:
            for interrupcion in tarea.interrupts:
                return interrupcion.id, interrupcion.value
        return None

    def pausa_pendiente(self, caso_id: str) -> dict[str, Any] | None:
        pendiente = self.interrupcion_pendiente(caso_id)
        return pendiente[1] if pendiente else None

    def contexto_del_caso(self, caso_id: str) -> Contexto:
        """El contexto se fija al iniciar el caso: una reanudación días después, desde otra sesión
        con otro modo en la barra lateral, conserva el modo y el operador del caso."""
        guardado = self.estado(caso_id).get("contexto")
        return Contexto(**guardado) if guardado else self.contexto

    def estado(self, caso_id: str) -> dict[str, Any]:
        return self.grafo.get_state(self._cfg(caso_id)).values

    def casos(self) -> list[str]:
        """Casos guardados en el checkpointer, del más reciente al más antiguo."""
        vistos: dict[str, None] = {}
        for tupla in self.grafo.checkpointer.list(None):
            vistos.setdefault(tupla.config["configurable"]["thread_id"], None)
        return list(vistos)

    def iniciar(self, caso_id: str, solicitud: Solicitud, segundos_pantalla: float = 0.0) -> Paso:
        """Inicia el caso. ``segundos_pantalla``: tiempo de la analista en la pantalla de ingreso
        (leer el correo, pegarlo, llenar el finiquito): la línea base lo incluye."""
        validar_caso_id(caso_id)
        tiempo = TiempoAnalista(interrupcion="ingreso", segundos=segundos_pantalla, hora=datetime.now(UTC))
        contexto = {k: v for k, v in asdict(self.contexto).items() if v is not None}
        entrada = {"caso_id": caso_id, "contexto": contexto, "solicitud": solicitud, "tiempos": [tiempo]}
        return self._tramo(caso_id, "inicio", entrada, segundos_pantalla)

    def reanudar(self, caso_id: str, respuesta: Any, segundos_pantalla: float = 0.0) -> Paso:
        validar_caso_id(caso_id)
        pendiente = self.pausa_pendiente(caso_id)
        if pendiente is None:
            raise ValueError(f"El caso {caso_id} no está esperando una respuesta")
        tramo = TRAMO_POR_INTERRUPCION[pendiente["tipo"]]
        sobre = {"respuesta": respuesta, "segundos_pantalla": segundos_pantalla}
        return self._tramo(caso_id, tramo, Command(resume=sobre), segundos_pantalla)

    # ------------------------------------------------------------------

    def _tramo(self, caso_id: str, tramo: str, entrada: Any, segundos_pantalla: float = 0.0) -> Paso:
        if not bitacora.activa():
            inicio = time.perf_counter()
            self.grafo.invoke(entrada, self._cfg(caso_id))
            return Paso(self.pausa_pendiente(caso_id), time.perf_counter() - inicio, None)

        import mlflow

        ctx = self.contexto if tramo == "inicio" else self.contexto_del_caso(caso_id)
        base = {
            "caso_id": caso_id,
            "tramo": tramo,
            "modo": ctx.modo,
            "operador": ctx.operador,
            "version": ctx.version,
            "modelo": ctx.modelo or "",
            "proveedor": ctx.proveedor or "",
            "proveedor_inferencia": ctx.proveedor_inferencia or "",
            "agentes": ctx.agentes,
            "canal": self.canal or "",
        }
        with mlflow.start_span(name=f"caso {caso_id} · {tramo}", span_type="CHAIN") as span:
            # Etiquetas base ANTES de invocar: si el grafo falla, la traza de error se encuentra por caso.
            mlflow.update_current_trace(tags={k: v for k, v in base.items() if v})
            span.set_inputs({"caso_id": caso_id, "tramo": tramo, "entrada": bitacora.serializable(entrada)})
            inicio = time.perf_counter()
            try:
                self.grafo.invoke(entrada, self._cfg_invocacion(caso_id))
            except Exception as error:
                latencia = time.perf_counter() - inicio
                mlflow.update_current_trace(
                    tags={"estado": "error", "error": type(error).__name__, "latencia_seg": f"{latencia:.3f}"}
                )
                raise
            latencia = time.perf_counter() - inicio
            pausa = self.pausa_pendiente(caso_id)
            span.set_outputs({"pausa": bitacora.serializable(pausa)})
            mlflow.update_current_trace(
                tags=self._etiquetas(caso_id, tramo, pausa, segundos_pantalla, latencia)
            )
            trace_id = span.trace_id
        registrado = None
        if pausa is None:
            registrado = self._registrar_run_seguro(caso_id, trace_id, latencia)
        return Paso(pausa, latencia, trace_id, registrado)

    def _etiquetas(
        self, caso_id: str, tramo: str, pausa: dict | None, segundos_pantalla: float, latencia: float
    ) -> dict[str, str]:
        valores = self.grafo.get_state(self._cfg(caso_id)).values
        ctx = self.contexto_del_caso(caso_id)
        entrada = valores.get("entrada")
        vigente = dictamen_vigente(valores)
        ultima = revision_vigente(valores)
        etiquetas = {
            "caso_id": caso_id,
            "tramo": tramo,
            "modo": ctx.modo,
            "operador": ctx.operador,
            "version": ctx.version,
            "modelo": ctx.modelo or "",
            "proveedor": ctx.proveedor or "",
            "proveedor_inferencia": ctx.proveedor_inferencia or "",
            "agentes": ctx.agentes,
            "canal": self.canal or "",
            "estado": "abierto" if pausa else "terminado",
            "siguiente": pausa["tipo"] if pausa else "",
            "decision_entrada": entrada.decision if entrada else "",
            "tipo": vigente.tipo.value if vigente else "",
            "decision_revision": ultima.decision if ultima and tramo == "revision" else "",
            "segundos_pantalla": f"{segundos_pantalla:.1f}",
            "latencia_seg": f"{latencia:.3f}",
        }
        return {k: v for k, v in etiquetas.items() if v != ""}

    def _registrar_run_seguro(self, caso_id: str, trace_id: str, latencia_actual: float) -> bool:
        """El caso ya está cerrado en el checkpointer: un fallo de MLflow no es un fallo del caso."""
        try:
            self.registrar_run(caso_id, trace_id, latencia_actual)
            return True
        except Exception:  # noqa: BLE001 - se informa y se puede reintentar con registrar_run
            log.warning(
                "No se pudo registrar el run del caso %s; reintentar con registrar_run(%r)",
                caso_id,
                caso_id,
                exc_info=True,
            )
            return False

    def registrar_run(self, caso_id: str, trace_id: str | None = None, latencia_actual: float = 0.0) -> bool:
        """Registra el run de un caso terminado a partir del checkpointer. Es idempotente.

        Sirve también para casos cuyo registro falló (servidor de MLflow caído): las métricas salen
        del estado guardado, no de la memoria del proceso. Devuelve False si el run ya existía.
        """
        import mlflow

        validar_caso_id(caso_id)
        if self.pausa_pendiente(caso_id) is not None:
            raise ValueError(f"El caso {caso_id} sigue abierto: no tiene run")
        existentes = mlflow.search_runs(
            experiment_ids=[bitacora.experimento_id()],
            filter_string=f"tags.caso_id = '{caso_id}'",
            output_format="list",
        )
        if existentes:
            return False
        valores = self.grafo.get_state(self._cfg(caso_id)).values
        metricas, parametros = metricas_del_caso(valores)
        trazas = bitacora.trazas_del_caso(caso_id)
        # La traza del tramo actual puede no haberse exportado todavía: se suma su latencia aparte.
        falta_actual = trace_id is not None and all(t.info.trace_id != trace_id for t in trazas)
        metricas["latencia_sistema_seg"] = sum(float(t.info.tags.get("latencia_seg", 0)) for t in trazas) + (
            latencia_actual if falta_actual else 0.0
        )
        metricas["n_tramos"] = len(trazas) + (1 if falta_actual else 0)
        entrada_tok = salida_tok = 0
        for t in trazas:
            uso = t.info.token_usage or {}
            entrada_tok += int(uso.get("input_tokens", 0))
            salida_tok += int(uso.get("output_tokens", 0))
        metricas["tokens_entrada"] = entrada_tok
        metricas["tokens_salida"] = salida_tok
        ctx = self.contexto_del_caso(caso_id)
        costo = (
            self.precios.costo(ctx.proveedor, ctx.modelo, entrada_tok, salida_tok) if self.precios else None
        )
        if costo is not None:
            metricas["costo_estimado_usd"] = costo
        etiquetas = {
            "caso_id": caso_id,
            "modo": ctx.modo,
            "operador": ctx.operador,
            "version": ctx.version,
            "proveedor": ctx.proveedor or "",
            "proveedor_inferencia": ctx.proveedor_inferencia or "",
            "agentes": ctx.agentes,
        }
        with mlflow.start_run(
            experiment_id=bitacora.experimento_id(), run_name=f"caso {caso_id}", tags=etiquetas
        ):
            mlflow.log_params({**parametros, "modelo": ctx.modelo or ""})
            mlflow.log_metrics(metricas)
            # La captura solo va como artefacto en demo y evaluación (sintéticas), nunca en operación (D24).
            ruta = valores["solicitud"].captura_ruta if valores.get("solicitud") else None
            if ctx.modo != "operacion" and ruta and os.path.exists(ruta):
                mlflow.log_artifact(ruta, artifact_path="captura")
        return True
