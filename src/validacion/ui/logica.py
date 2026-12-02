"""Lógica de la interfaz sin Streamlit: formato, resaltado, cronómetro y armado de respuestas.

Todo lo que se puede probar sin dibujar vive aquí; ``app_streamlit.py`` solo dibuja y llama.
"""

from __future__ import annotations

import html
import re
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from validacion.verificacion_entrada import CAMPOS

GUATEMALA = ZoneInfo("America/Guatemala")

NOMBRES_TIPO = {
    "T1": "T1 · Homónimo",
    "T2": "T2 · Pago registrado",
    "T3": "T3 · Sin pago registrado",
    "T4": "T4 · Recepción de finiquito",
    "T5": "T5 · Finiquito válido",
    "T6": "T6 · Finiquito fraudulento",
    "E": "E · Escalamiento a la analista",
    "X": "X · Fuera de la tarea / otra lista",
    "P": "P · Pedido de datos",
}
TIPOS_RECLASIFICABLES = [t for t in NOMBRES_TIPO if t != "P"]  # se reclasifica desde P, nunca hacia P
NOMBRE_T4_FRAUDE = "T4 · Verificación de cuenta (estatus Fraude)"
RESULTADOS = {
    "valido": "Válido",
    "fraudulento": "Fraudulento",
    "cancelada": "Cancelada (pagada)",
    "pendiente": "Pendiente",
}


def nombre_tipo(dictamen: dict[str, Any]) -> str:
    if dictamen.get("tipo") == "T4" and dictamen.get("motivo_verificacion") == "fraude":
        return NOMBRE_T4_FRAUDE
    return NOMBRES_TIPO.get(dictamen.get("tipo"), dictamen.get("tipo"))


NOMBRES_CAMPO = {
    "primer_nombre": "Primer nombre",
    "segundo_nombre": "Segundo nombre",
    "primer_apellido": "Primer apellido",
    "segundo_apellido": "Segundo apellido",
    "apellido_casada": "Apellido de casada",
    "nit": "NIT",
    "dpi": "DPI",
    "fecha_nacimiento": "Fecha de nacimiento",
}
DECISIONES_ENTRADA = ("valida", "pedir_dato", "trasladar", "fuera_de_tarea")
NOMBRES_DECISION_ENTRADA = {
    "valida": "Válida: investigar",
    "pedir_dato": "Pedir un dato al ejecutivo",
    "trasladar": "Trasladar a otra área (otra lista)",
    "fuera_de_tarea": "Fuera de la tarea",
}
ESPERA = {
    "confirmar_entrada": "confirmar entrada",
    "revision": "revisión",
    "verificacion_finiquito": "verificación",
}
_CASO = re.compile(r"^C-(\d{8})-(\d{3})$")


def hora_gt(valor: datetime | str | None) -> str:
    if valor is None:
        return ""
    if isinstance(valor, str):
        valor = datetime.fromisoformat(valor)
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=UTC)
    return valor.astimezone(GUATEMALA).strftime("%d/%m/%Y %H:%M")


def sugerir_caso_id(existentes: list[str], hoy: date | None = None) -> str:
    """C-AAAAMMDD-NNN con el siguiente correlativo del día."""
    dia = (hoy or datetime.now(GUATEMALA).date()).strftime("%Y%m%d")
    usados = [int(m.group(2)) for c in existentes if (m := _CASO.match(c)) and m.group(1) == dia]
    return f"C-{dia}-{max(usados, default=0) + 1:03d}"


def resaltar_correo(correo: str, datos: dict[str, Any]) -> str:
    """HTML del correo con cada dato extraído resaltado en su posición (Fuente.posicion)."""
    marcas = []
    for campo, valor in (datos or {}).items():
        if not valor or valor["fuente"]["origen"] != "correo" or not valor["fuente"].get("posicion"):
            continue
        inicio, fin = valor["fuente"]["posicion"]
        marcas.append((inicio, fin, NOMBRES_CAMPO.get(campo, campo)))
    partes, cursor = [], 0
    for inicio, fin, etiqueta in sorted(marcas):
        if inicio < cursor:  # se ignora una marca solapada
            continue
        partes.append(html.escape(correo[cursor:inicio]))
        partes.append(f'<mark title="{html.escape(etiqueta)}">{html.escape(correo[inicio:fin])}</mark>')
        cursor = fin
    partes.append(html.escape(correo[cursor:]))
    return "".join(partes).replace("\n", "<br>")


def clave_cronometro(caso_id: str, id_interrupcion: str) -> str:
    """Una clave por interrupción pendiente: los reruns de Streamlit no reinician el cronómetro y
    cada reenvío (interrupción nueva) empieza de cero."""
    return f"cronometro|{caso_id}|{id_interrupcion}"


def armar_confirmacion(
    entrada: dict[str, Any],
    formulario: dict[str, str | None],
    decision: str,
    comentario: str = "",
    denegacion: str | None = None,
) -> dict[str, Any]:
    """ConfirmacionEntrada con SOLO lo que la analista cambió (lo demás conserva su origen)."""
    actuales = {c: (entrada["datos"].get(c) or {}).get("valor") for c in CAMPOS}
    valores = {}
    for campo, texto in formulario.items():
        nuevo = (texto or "").strip() or None
        if nuevo != actuales.get(campo):
            valores[campo] = nuevo
    respuesta: dict[str, Any] = {"valores": valores}
    if decision != entrada["decision"]:
        respuesta["decision"] = decision
    if comentario.strip():
        respuesta["comentario"] = comentario.strip()
    if denegacion is not None:
        actual = (entrada.get("denegacion") or {}).get("valor") or ""
        if denegacion.strip() != actual.strip():
            respuesta["denegacion"] = denegacion.strip()
    return respuesta


def editados(borradores: list[dict[str, Any]], textos: dict[int, str]) -> dict[int, str]:
    return {
        i: t
        for i, t in textos.items()
        if i < len(borradores) and t.strip() != borradores[i]["cuerpo"].strip()
    }


def armar_revision(
    borradores: list[dict[str, Any]],
    textos: dict[int, str],
    accion: str,
    tipo_corregido: str | None = None,
    comentario: str = "",
) -> dict[str, Any]:
    """Un solo «Aprobar»: si algún texto cambió se envía como corregido, si no como aprobado."""
    respuesta: dict[str, Any]
    if accion == "aprobar":
        cambios = editados(borradores, textos)
        respuesta = (
            {"decision": "corregido", "textos_finales": cambios} if cambios else {"decision": "aprobado"}
        )
    elif accion == "descartar":
        respuesta = {"decision": "descartado"}
    elif accion == "reclasificar":
        respuesta = {"decision": "reclasificado", "tipo_corregido": tipo_corregido}
    else:
        raise ValueError(f"Acción desconocida: {accion}")
    if comentario.strip():
        respuesta["comentario"] = comentario.strip()
    return respuesta


def descripcion_envio(borradores: list[dict[str, Any]], textos: dict[int, str]) -> str:
    n = len(editados(borradores, textos))
    if not n:
        return "Se enviará como: aprobado"
    return f"Se enviará como: corregido ({n} borrador{'es' if n > 1 else ''} editado{'s' if n > 1 else ''})"


def fuente_legible(fuente: dict[str, Any]) -> str:
    if fuente.get("archivo"):
        return " · ".join(
            str(p) for p in (fuente["archivo"], fuente.get("hoja"), f"fila {fuente.get('fila')}") if p
        )
    if fuente.get("origen") == "correo" and fuente.get("posicion"):
        return f"correo (car. {fuente['posicion'][0]}–{fuente['posicion'][1]})"
    return fuente.get("origen", "")


def dias_desde(hora: datetime | None, ahora: datetime | None = None) -> int | None:
    if hora is None:
        return None
    ahora = ahora or datetime.now(UTC)
    return (ahora.astimezone(GUATEMALA).date() - hora.astimezone(GUATEMALA).date()).days


def ultima_aprobacion_t4(estado: dict[str, Any]) -> datetime | None:
    """Hora en que se aprobó la revisión del T4 (último tiempo de revisión antes de la verificación)."""
    tiempos = [t for t in estado.get("tiempos") or [] if t.interrupcion == "revision"]
    return tiempos[-1].hora if tiempos else None
