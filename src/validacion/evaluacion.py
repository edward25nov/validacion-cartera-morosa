"""Evaluación de los 51 casos (``evaluacion/casos.json``) con los agentes reales y los datos congelados.

Dos modos:

- ``referencia``: la extracción del correo y la lectura de la captura son las correctas (salen de
  ``entradas.json``). Mide **solo las reglas** (Investigador, Dictaminador y Redactor), sin LLM ni costo.
- ``llm``: el Receptor real (Claude) extrae del correo y lee la captura. Mide el sistema de punta a punta.

Cada caso recorre el grafo como lo haría la analista sin cambiar nada: confirma la #0, aprueba la #1 y,
si hay verificación, responde la #2 con el resultado del caso. Se compara contra el esperado, que salió
de las hojas de la analista (o de un supuesto del equipo, D27), y se reportan dos exactitudes: la total y
la de las reglas validadas por la analista.
"""

from __future__ import annotations

import json
import tempfile
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from validacion.esquemas import Finiquito, Solicitud
from validacion.fuentes import Fuentes, leer_configuracion
from validacion.grafo import Agentes, construir_grafo, tipos_del_estado
from validacion.investigador import crear_investigar
from validacion.receptor import Extraccion
from validacion.redactor import crear_redactar, cuentas_en
from validacion.reglas import crear_dictaminar
from validacion.servicio import Contexto, ServicioCasos
from validacion.vision import LecturaCaptura, guardar_captura, preparar_imagen, sha256

RAIZ = Path(__file__).resolve().parents[2]
CASOS = RAIZ / "evaluacion" / "casos.json"
DATOS = RAIZ / "evaluacion" / "datos"
EJEMPLOS = RAIZ / "datos" / "ejemplos"
LISTA_DE_CAPTURA = {
    "captura_lista_gris.png": "Lista Gris",
    "captura_lista_negra.png": "Lista Negra",
    "captura_inyeccion.png": "Lista Negra",
}
HORA_FIJA = datetime(2026, 12, 1, 9, tzinfo=ZoneInfo("America/Guatemala"))
TIPOS_DICTAMEN = {"T1", "T2", "T3", "T4", "T5", "T6"}
LISTA_DE_MENSAJE = {"Gris": "Lista Gris", "Negra": "Lista Negra", "referencia": "Lista de referencia"}


@dataclass
class Resultado:
    caso: str
    grupo: str
    origen_regla: str
    ok: bool
    esperado: str
    obtenido: str
    detalle: str = ""


def _lista_del_mensaje(mensaje: str | None) -> str | None:
    if not mensaje:
        return None
    for clave, lista in LISTA_DE_MENSAJE.items():
        if clave in mensaje:
            return lista
    return None


def extractor_de_referencia(entradas: dict[str, dict[str, Any]]) -> Callable[[Solicitud], Extraccion]:
    """La extracción correcta: los valores literales del correo y la clasificación según la denegación."""
    por_correo = {e["correo"]: e for e in entradas.values()}

    def extraer(solicitud: Solicitud) -> Extraccion:
        e = por_correo[solicitud.correo_original]
        lista = LISTA_DE_CAPTURA.get(e["captura"] or "") or _lista_del_mensaje(e["mensaje"])
        otra = lista is not None and lista != "Lista Gris"
        return Extraccion(
            clasificacion="otra_lista" if otra else "lista_gris",
            lista_detectada=lista if otra else None,
            motivo="extracción de referencia (evaluación de reglas)",
            valores=e["valores_correo"],
        )

    return extraer


def lector_de_referencia() -> Callable[[bytes], LecturaCaptura]:
    por_huella = {
        sha256(preparar_imagen((EJEMPLOS / nombre).read_bytes())): lista
        for nombre, lista in LISTA_DE_CAPTURA.items()
    }

    def leer(datos: bytes) -> LecturaCaptura:
        lista = por_huella[sha256(datos)]
        return LecturaCaptura(
            legible=True, transcripcion=f"Cliente registrado en {lista}", lista_detectada=lista
        )

    return leer


def evaluar(
    modo: str = "referencia",
    extraer: Callable[[Solicitud], Extraccion] | None = None,
    leer_captura: Callable[[bytes], LecturaCaptura | None] | None = None,
    datos_dir: Path = DATOS,
    ruta_casos: Path = CASOS,
    contexto: Contexto | None = None,
    precios: Any = None,
    cerrar: bool = False,
) -> list[Resultado]:
    """``cerrar``: aprueba la revisión pendiente al final de cada caso para que quede su run en la bitácora
    (minutos, tokens y costo). La hora del saludo es fija: el resultado no depende de cuándo se corre."""
    doc = json.loads(ruta_casos.read_text(encoding="utf-8"))
    entradas = json.loads((datos_dir / "entradas.json").read_text(encoding="utf-8"))
    fuentes = Fuentes.cargar(datos_dir, leer_configuracion(RAIZ / "configs" / "fuentes.yaml"))
    if modo == "referencia":
        extraer, leer_captura = extractor_de_referencia(entradas), lector_de_referencia()
    assert extraer is not None, "el modo llm necesita el extractor (y el lector) del Receptor real"
    redactar = crear_redactar(reloj=lambda: HORA_FIJA)
    agentes = Agentes(extraer, crear_investigar(fuentes), crear_dictaminar(), redactar, leer_captura)
    contexto = contexto or Contexto(modo="evaluacion", agentes="real")
    checkpointer = InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=tipos_del_estado()))
    servicio = ServicioCasos(construir_grafo(agentes, checkpointer), contexto, precios)
    resultados = []
    with tempfile.TemporaryDirectory() as tmp:
        for caso in doc["casos"]:
            resultados.append(_un_caso(servicio, caso, entradas[caso["id"]], fuentes, Path(tmp)))
            if cerrar:
                while servicio.pausa_pendiente(caso["id"]) is not None:
                    pausa = servicio.pausa_pendiente(caso["id"])
                    respuesta = (
                        {"decision": "aprobado"} if pausa["tipo"] == "revision" else caso["verificacion"]
                    )
                    servicio.reanudar(caso["id"], respuesta)
    return resultados


def _un_caso(servicio: ServicioCasos, caso: dict, entrada: dict, fuentes: Fuentes, tmp: Path) -> Resultado:
    esperado = caso["esperado"]
    ruta = huella = None
    if entrada["captura"]:
        ruta, huella = guardar_captura(
            tmp, caso["id"], preparar_imagen((EJEMPLOS / entrada["captura"]).read_bytes())
        )
    finiquito = Finiquito.model_validate(entrada["finiquito"]) if entrada["finiquito"] else None
    solicitud = Solicitud(
        correo_original=entrada["correo"],
        mensaje_denegacion=entrada["mensaje"],
        finiquito=finiquito,
        captura_ruta=ruta,
        captura_sha256=huella,
    )
    cid = caso["id"]
    pausa = servicio.iniciar(cid, solicitud).pausa
    pausa = servicio.reanudar(cid, {"valores": {}}).pausa  # la #0 se confirma sin cambios
    entrada_final = servicio.estado(cid)["entrada"]
    obtenido_decision = entrada_final.decision

    def resultado(ok: bool, obtenido: str, detalle: str = "") -> Resultado:
        esp = esperado["tipo"] or esperado["decision_entrada"]
        if esperado.get("tipo_final") and esperado["tipo_final"] != esperado["tipo"]:
            esp = f"{esp}→{esperado['tipo_final']}"
        return Resultado(cid, caso["grupo"], caso["origen_regla"], ok, esp, obtenido, detalle)

    if esperado["decision_entrada"] != "valida":
        ok = obtenido_decision == esperado["decision_entrada"]
        return resultado(ok, obtenido_decision, "; ".join(entrada_final.faltantes))
    if obtenido_decision != "valida":
        return resultado(False, obtenido_decision, f"entrada: {obtenido_decision} {entrada_final.faltantes}")
    dictamen = pausa.get("dictamen") or {}
    tipo = dictamen.get("tipo")
    problemas = []
    if tipo != esperado["tipo"]:
        problemas.append(f"tipo {tipo} ({', '.join(dictamen.get('reglas_aplicadas', []))})")
    if (
        esperado.get("cuentas_pendientes")
        and len(dictamen.get("cuentas", [])) != esperado["cuentas_pendientes"]
    ):
        problemas.append(
            f"cuentas pendientes {len(dictamen.get('cuentas', []))} ≠ {esperado['cuentas_pendientes']}"
        )
    if esperado.get("dato_faltante") and dictamen.get("dato_faltante") != esperado["dato_faltante"]:
        problemas.append(f"dato faltante {dictamen.get('dato_faltante')!r}")
    evidencia = servicio.estado(cid).get("evidencia")
    for b in pausa.get("borradores") or []:
        if not b["verificacion"]["ok"]:
            problemas.append(
                f"borrador {b['plantilla_id']} sin verificar: {b['verificacion']['no_encontrados']}"
            )
        if cuentas_en(b["cuerpo"], evidencia):
            problemas.append(f"borrador {b['plantilla_id']} con número de cuenta")
    obtenido = tipo or "—"
    if caso["verificacion"] and tipo == "T4":
        servicio.reanudar(cid, {"decision": "aprobado"})
        pausa = servicio.reanudar(cid, caso["verificacion"]).pausa
        final = (pausa.get("dictamen") or {}).get("tipo")
        obtenido = f"T4→{final}"
        if final != esperado["tipo_final"]:
            problemas.append(f"tras la verificación {final} ≠ {esperado['tipo_final']}")
    return resultado(not problemas, obtenido, "; ".join(problemas))


def resumen(resultados: list[Resultado]) -> dict[str, Any]:
    def exactitud(rs: list[Resultado]) -> float | None:
        return sum(r.ok for r in rs) / len(rs) if rs else None

    analista = [r for r in resultados if r.origen_regla == "analista"]
    supuestos = [r for r in resultados if r.origen_regla == "supuesto_equipo"]
    por_grupo = {
        g: f"{sum(r.ok for r in resultados if r.grupo == g)}/{n}"
        for g, n in Counter(r.grupo for r in resultados).items()
    }
    # Meta de la propuesta: ≥ 34 de 36 bien clasificados en los 6 tipos de dictamen. Subconjunto equivalente:
    # los casos cuyo esperado final es T1–T6 y que dependen de reglas de la analista.
    dictamen = [r for r in analista if r.esperado.split("→")[-1] in TIPOS_DICTAMEN]
    return {
        "casos": len(resultados),
        "t1_t6_reglas_analista": f"{sum(r.ok for r in dictamen)}/{len(dictamen)}",
        "exactitud_total": exactitud(resultados),
        "exactitud_reglas_analista": exactitud(analista),
        "exactitud_supuestos_equipo": exactitud(supuestos),
        "por_grupo": por_grupo,
        "fallas": [asdict(r) for r in resultados if not r.ok],
    }
