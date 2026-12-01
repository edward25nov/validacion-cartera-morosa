"""Extracto legible de la bitácora de un caso para el documento final (sección 4).

    python scripts/extracto_bitacora.py <caso_id> [--salida docs/bitacora/<caso_id>.md] [--completo]

Lee las trazas del caso en MLflow (MLFLOW_TRACKING_URI, MLFLOW_EXPERIMENTO) y escribe una tabla
markdown por tramo con la hora de Guatemala, los nodos, las fuentes consultadas y las etiquetas.

Por defecto es RESUMIDO: muestra los nodos del grafo, las piezas propias (PARSER, RETRIEVER, TOOL)
y las llamadas al modelo (CHAT_MODEL, con sus tokens), y oculta los pasos internos de LangChain
(Runnable*, parsers de salida). Con --completo muestra todos los spans; MLflow siempre los guarda.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from validacion import bitacora

GUATEMALA = ZoneInfo("America/Guatemala")
TIPOS_VISIBLES = {"AGENT", "PARSER", "RETRIEVER", "TOOL", "CHAT_MODEL", "LLM"}
# Spans CHAIN propios que también se muestran (nodos humanos y pasos de redacción).
NOMBRES_PROPIOS = {
    "confirmar_entrada",
    "revision",
    "espera_verificacion",
    "reclasificacion",
    "redactar_con_respaldo",
}
ETIQUETAS = ("decision_entrada", "tipo", "decision_revision", "segundos_pantalla", "latencia_seg", "estado")


def _hora(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).astimezone(GUATEMALA).strftime("%d/%m/%Y %H:%M:%S")


def _fuentes(span) -> list[str]:
    salida = span.outputs if isinstance(span.outputs, list) else []
    return [
        f"{r['fuente']['archivo']}:{r['fuente']['fila']}"
        for r in salida
        if isinstance(r, dict) and isinstance(r.get("fuente"), dict) and r["fuente"].get("archivo")
    ]


def visible(nombre: str, tipo: str) -> bool:
    """¿Se muestra el span en el extracto resumido?"""
    if nombre.startswith("Runnable") or nombre.endswith("OutputParser"):
        return False
    return tipo in TIPOS_VISIBLES or nombre in NOMBRES_PROPIOS


def es_pausa(span) -> bool:
    """Una pausa para la analista (NO es un error del sistema).

    Trazas nuevas: el tracer de la bitácora y nuestro span la marcan con ``interrupcion=True`` y en OK.
    Trazas anteriores (con ``mlflow.langchain.autolog``): el span de LangGraph la registraba como
    excepción GraphInterrupt en ERROR; se sigue reconociendo así para poder leerlas."""
    if (span.attributes or {}).get("interrupcion"):
        return True
    return any(
        e.name == "exception" and (e.attributes or {}).get("exception.type") == "GraphInterrupt"
        for e in span.events or []
    )


def duplicados(spans) -> set[str]:
    """Spans de LangGraph (tracer o autolog) que envuelven a nuestro span del mismo nodo: en el resumido
    se muestra uno."""
    hijos = {(s.parent_id, s.name) for s in spans}
    return {s.span_id for s in spans if (s.span_id, s.name) in hijos}


def _tokens(span) -> str:
    uso = (span.attributes or {}).get("mlflow.chat.tokenUsage")
    if isinstance(uso, str):
        try:
            uso = json.loads(uso)
        except ValueError:
            return ""
    if not isinstance(uso, dict):
        return ""
    return f"{uso.get('input_tokens', 0)} / {uso.get('output_tokens', 0)}"


def _resumen(valor, largo: int = 90) -> str:
    texto = json.dumps(valor, ensure_ascii=False, default=str) if valor is not None else ""
    texto = texto.replace("|", "\\|").replace("\n", " ")
    return texto if len(texto) <= largo else texto[: largo - 1] + "…"


def generar_extracto(caso_id: str, completo: bool = False) -> str:
    trazas = bitacora.trazas_del_caso(caso_id)
    if not trazas:
        raise SystemExit(f"No hay trazas para el caso {caso_id!r}")
    lineas = [f"# Bitácora del caso `{caso_id}`", ""]
    primera = trazas[0].info.tags
    lineas.append(
        f"Modo: **{primera.get('modo', '')}** · Operador: **{primera.get('operador', '')}** · "
        f"Versión: `{primera.get('version') or 'sin dato'}` · Horas en America/Guatemala"
        f"{'' if completo else ' · Extracto resumido (sin pasos internos de LangChain)'}."
    )
    for traza in trazas:
        info = traza.info
        etiquetas = " · ".join(f"{k}={info.tags[k]}" for k in ETIQUETAS if k in info.tags)
        lineas += [
            "",
            f"## {_hora(info.request_time)} · tramo «{info.tags.get('tramo', '')}»",
            "",
            etiquetas,
            "",
        ]
        lineas += [
            "| Paso | Tipo | ms | Estado | Tokens (entrada / salida) | Salida (resumen) | Fuentes |",
            "|---|---|---|---|---|---|---|",
        ]
        raiz = min(traza.data.spans, key=lambda s: s.start_time_ns)
        ocultos = set() if completo else duplicados(traza.data.spans)
        for span in sorted(traza.data.spans, key=lambda s: s.start_time_ns):
            if span is raiz or (not completo and not visible(span.name, str(span.span_type))):
                continue
            if span.span_id in ocultos:
                continue
            ms = (span.end_time_ns - span.start_time_ns) / 1e6 if span.end_time_ns else 0
            estado = str(span.status.status_code).rsplit(".", 1)[-1]
            if es_pausa(span) and not completo:
                estado = "PAUSA"
            fuentes = ", ".join(_fuentes(span)) or ""
            salida = _resumen(span.outputs)
            tokens = _tokens(span)
            lineas.append(
                f"| {span.name} | {span.span_type} | {ms:.1f} | {estado} | {tokens} | {salida} | {fuentes} |"
            )
    return "\n".join(lineas) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("caso_id")
    parser.add_argument("--salida", type=Path)
    parser.add_argument("--completo", action="store_true", help="incluye los pasos internos de LangChain")
    args = parser.parse_args()
    if not bitacora.activar(langchain=False):
        raise SystemExit("Define MLFLOW_TRACKING_URI (p. ej. http://localhost:5001)")
    texto = generar_extracto(args.caso_id, completo=args.completo)
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(texto, encoding="utf-8")
        print(f"Extracto escrito en {args.salida}", file=sys.stderr)
    else:
        print(texto)


if __name__ == "__main__":
    main()
