"""Agente 4 · Redactor: verificación de datos y respaldo determinista (D2, D15).

Las plantillas llevan marcadores ``{{NOMBRE}}``. El modelo solo ajusta la redacción del texto CON
los marcadores; los valores se insertan después, desde la evidencia. Luego:

- ``verificar_borrador`` revisa que toda cifra del texto final (NIT, DPI, cuentas, fechas, años)
  venga de un valor con fuente. Si aparece una cifra que no está en los campos, el borrador falla.
- ``redactar_con_respaldo`` intenta con el modelo hasta dos veces; si falla, usa la plantilla sin
  ajuste (solo los marcadores reemplazados), que pasa la verificación por construcción. El
  borrador queda marcado con ``origen`` = ``llm`` o ``plantilla_pura``.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from validacion.bitacora import traza
from validacion.esquemas import ValorConFuente, VerificacionDatos

_MARCADOR = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
# Secuencias con dígitos, unidas por guion, barra o punto (NIT, cuentas, fechas, años). Los espacios
# cortan la secuencia, así un DPI «3264 81579 0901» se revisa por grupos.
_CIFRA = re.compile(r"[0-9][0-9Kk\-/.]*[0-9Kk]|[0-9]")

AjusteLLM = Callable[[str], str]


def marcadores(texto: str) -> set[str]:
    return set(_MARCADOR.findall(texto))


def rellenar(plantilla: str, campos: dict[str, ValorConFuente]) -> str:
    def sustituir(m: re.Match[str]) -> str:
        nombre = m.group(1)
        if nombre not in campos:
            raise KeyError(f"Falta el valor del marcador {{{{{nombre}}}}}")
        return campos[nombre].valor

    return _MARCADOR.sub(sustituir, plantilla)


def _alnum(texto: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", texto).upper()


@traza("verificar_borrador", "TOOL", lambda r: {"ok": r.ok, "no_encontrados": len(r.no_encontrados)})
def verificar_borrador(
    texto: str, campos: dict[str, ValorConFuente], plantilla: str = ""
) -> VerificacionDatos:
    """Toda cifra del texto debe ser un valor con fuente completo, uno de sus grupos (p. ej. un bloque
    del DPI) o una cifra del texto fijo de la plantilla. No basta con estar contenida en otro valor:
    un «4» suelto no se acepta porque el NIT tenga un 4."""
    permitidos: set[str] = set()
    for v in campos.values():
        permitidos.add(_alnum(v.valor))
        permitidos.update(_alnum(grupo) for grupo in v.valor.split())
    permitidos.update(_alnum(c) for c in _CIFRA.findall(_MARCADOR.sub(" ", plantilla)))
    no_encontrados = [cifra for cifra in _CIFRA.findall(texto) if _alnum(cifra) not in permitidos]
    if _MARCADOR.search(texto):
        no_encontrados.extend(f"{{{{{m}}}}} sin reemplazar" for m in sorted(marcadores(texto)))
    return VerificacionDatos(ok=not no_encontrados, no_encontrados=no_encontrados)


# Frases que expresan el resultado del dictamen. El texto ajustado debe contener exactamente las mismas
# que la plantilla: el modelo no puede agregar «ya fue eliminado» a un T3 ni quitar «no es válido» a un T6.
# Se comparan sin tildes y en minúsculas; las raíces cubren género y número (pagado/pagada/pagados).
FRASES_DICTAMEN = (
    "eliminad",
    "homonim",
    "pagad",
    "pago registrado",
    "no es valid",
    "no aplica",
    "es valid",
    "deuda pendiente",
    "deuda registrada",
    "fraud",
    "finiquito",
    "cancelad",
    "traslad",
    "refiero",
    "puede continuar",
    "pueden continuar",
    "no corresponde",
)

_PALABRA = re.compile(r"[^\W\d_]+", re.UNICODE)
_INICIO_ORACION = re.compile(r"(^|[.!?¡¿:;\n])\s*$")
# Un punto de abreviatura de tratamiento no cierra la oración: «Sr. Pérez» sigue siendo nombre propio.
_ABREVIATURA = re.compile(r"\b(Sr|Sra|Srta|Lic|Licda|Dr|Dra|Ing|Inga|Don|Doña)\.\s*$", re.IGNORECASE)


def _plano(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c)).lower()


def frases_de_dictamen(texto: str) -> set[str]:
    plano = _plano(texto)
    return {f for f in FRASES_DICTAMEN if f in plano}


_FIN_ORACION = re.compile(r"(?<=[.!?])\s+|\n+")


def _comparable(texto: str) -> str:
    return re.sub(r"\s+", " ", _plano(texto)).strip().rstrip(".!?").strip()


def oraciones_bloqueadas(plantilla: str) -> list[str]:
    """Oraciones de la plantilla que expresan el dictamen: el modelo no puede tocarlas."""
    return [o.strip() for o in _FIN_ORACION.split(plantilla) if o.strip() and frases_de_dictamen(o)]


@traza("verificar_ajuste", "TOOL", lambda r: {"problemas": len(r)})
def verificar_ajuste(plantilla: str, ajustado: str) -> list[str]:
    """Problemas del texto ajustado por el modelo, ANTES de insertar los valores.

    Alcance: garantiza marcadores, que las oraciones con el dictamen queden intactas, que no se
    agreguen frases de dictamen y que no aparezcan nombres propios nuevos fuera del inicio de oración;
    el modelo solo puede tocar saludo, cierre y conectores. No juzga el estilo. El modelo nunca ve
    los valores, así que un nombre propio que no está en la plantilla solo puede ser inventado.
    """
    problemas: list[str] = []
    if marcadores(ajustado) != marcadores(plantilla):
        problemas.append("marcadores distintos a los de la plantilla")
    agregadas = frases_de_dictamen(ajustado) - frases_de_dictamen(plantilla)
    quitadas = frases_de_dictamen(plantilla) - frases_de_dictamen(ajustado)
    if agregadas:
        problemas.append(f"frases de dictamen agregadas: {sorted(agregadas)}")
    # Comparar solo qué frases aparecen no basta: «aún no ha sido eliminado» conserva «eliminad».
    # Las oraciones con el dictamen deben aparecer idénticas (sin tildes, mayúsculas ni espacios extra).
    # Oración contra oración (no subcadena): «No es cierto que se validó y…» contiene la oración
    # bloqueada pero no es la misma oración.
    oraciones_ajustado = {_comparable(o) for o in _FIN_ORACION.split(ajustado) if o.strip()}
    alteradas = [o for o in oraciones_bloqueadas(plantilla) if _comparable(o) not in oraciones_ajustado]
    if alteradas:
        problemas.append(f"oraciones de dictamen alteradas: {alteradas}")
    if quitadas:
        problemas.append(f"frases de dictamen quitadas: {sorted(quitadas)}")
    sin_marcadores = _MARCADOR.sub(" ", ajustado)
    # Una palabra de la plantilla en mayúsculas o sin tilde no es nueva.
    palabras_plantilla = {_plano(p) for p in _PALABRA.findall(_MARCADOR.sub(" ", plantilla))}

    def inicio_de_oracion(posicion: int) -> bool:
        previo = sin_marcadores[:posicion]
        return bool(_INICIO_ORACION.search(previo)) and not _ABREVIATURA.search(previo)

    nuevas = sorted(
        {
            m.group()
            for m in _PALABRA.finditer(sin_marcadores)
            if m.group()[0].isupper()
            and _plano(m.group()) not in palabras_plantilla
            and not inicio_de_oracion(m.start())
        }
    )
    if nuevas:
        problemas.append(f"nombres propios que no están en la plantilla: {nuevas}")
    return problemas


@dataclass(frozen=True)
class Redaccion:
    cuerpo: str
    verificacion: VerificacionDatos
    origen: str  # "llm" | "plantilla_pura"
    intentos_llm: int
    motivos_respaldo: tuple[str, ...] = ()


@traza("redactar_con_respaldo", "CHAIN", lambda r: {"origen": r.origen, "intentos_llm": r.intentos_llm})
def redactar_con_respaldo(
    plantilla: str, campos: dict[str, ValorConFuente], ajustar: AjusteLLM | None, intentos: int = 2
) -> Redaccion:
    usados = 0
    motivos: list[str] = []
    if ajustar is not None:
        for _ in range(intentos):
            usados += 1
            try:
                ajustado = ajustar(plantilla)
            except Exception as error:  # noqa: BLE001 - cualquier falla del modelo activa el respaldo
                motivos.append(f"intento {usados}: error del modelo ({type(error).__name__})")
                continue
            problemas = verificar_ajuste(plantilla, ajustado)
            if not problemas:
                cuerpo = rellenar(ajustado, campos)
                verificacion = verificar_borrador(cuerpo, campos, plantilla)
                if verificacion.ok:
                    return Redaccion(cuerpo, verificacion, "llm", usados, tuple(motivos))
                problemas = [f"cifras sin fuente: {verificacion.no_encontrados}"]
            motivos.extend(f"intento {usados}: {p}" for p in problemas)
    cuerpo = rellenar(plantilla, campos)
    return Redaccion(
        cuerpo, verificar_borrador(cuerpo, campos, plantilla), "plantilla_pura", usados, tuple(motivos)
    )
