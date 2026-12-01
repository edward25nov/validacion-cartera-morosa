"""Verificación literal de los datos que el modelo extrae del correo (D14).

El modelo propone valores (nombre, NIT, DPI, fecha de nacimiento); aquí se acepta solo lo que
aparece en el correo. El valor que se guarda es el TEXTO DEL CORREO en esa posición, no el que
escribió el modelo, y lleva su ``Fuente(origen="correo", posicion=(inicio, fin))``. Lo que no
aparece se descarta: nunca se completa ni se infiere.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

from validacion.bitacora import traza
from validacion.esquemas import DatosSolicitud, Fuente, ValorConFuente

CAMPOS_NOMBRE = ("primer_nombre", "segundo_nombre", "primer_apellido", "segundo_apellido", "apellido_casada")
CAMPOS_IDENTIFICADOR = ("nit", "dpi")
CAMPOS_FECHA = ("fecha_nacimiento",)
CAMPOS = CAMPOS_NOMBRE + CAMPOS_IDENTIFICADOR + CAMPOS_FECHA

_SEP = r"[\s.\-/]?"
_FORMATOS_FECHA = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d")


def _base(caracter: str) -> str:
    """Letra sin tilde y en mayúscula, conservando la longitud (1 carácter → 1 carácter)."""
    sin_tilde = unicodedata.normalize("NFD", caracter)[0]
    mayuscula = sin_tilde.upper()
    return mayuscula if len(mayuscula) == 1 else sin_tilde


def _normalizar_texto(texto: str) -> str:
    return "".join(_base(c) for c in texto)


def parsear_fecha(valor: str) -> date | None:
    texto = valor.strip()
    for formato in _FORMATOS_FECHA:
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None


def _patron_nombre(valor: str) -> re.Pattern[str] | None:
    palabras = _normalizar_texto(valor).split()
    if not palabras:
        return None
    return re.compile(r"(?<!\w)" + r"\s+".join(re.escape(p) for p in palabras) + r"(?!\w)")


def _patron_identificador(valor: str) -> re.Pattern[str] | None:
    alnum = re.sub(r"[^0-9A-Za-z]", "", valor).upper()
    if not alnum:
        return None
    cuerpo = _SEP.join(re.escape(c) for c in alnum)
    return re.compile(r"(?<![0-9A-Z])" + cuerpo + r"(?![0-9A-Z])")


def _patron_fecha(valor: str) -> re.Pattern[str] | None:
    fecha = parsear_fecha(valor)
    if fecha is None:
        return None
    d, m, a = fecha.day, fecha.month, fecha.year
    dmy = rf"0?{d}[/.\-]0?{m}[/.\-]{a}"
    ymd = rf"{a}-{m:02d}-{d:02d}"
    return re.compile(rf"(?<!\d)(?:{dmy}|{ymd})(?!\d)")


def localizar(correo: str, campo: str, valor: str) -> tuple[int, int] | None:
    """Posición (inicio, fin) del valor en el correo, o None si no aparece."""
    if campo in CAMPOS_NOMBRE:
        patron = _patron_nombre(valor)
    elif campo in CAMPOS_IDENTIFICADOR:
        patron = _patron_identificador(valor)
    elif campo in CAMPOS_FECHA:
        patron = _patron_fecha(valor)
    else:
        raise ValueError(f"Campo desconocido: {campo}")
    if patron is None:
        return None
    m = patron.search(_normalizar_texto(correo))
    return (m.start(), m.end()) if m else None


@traza(
    "verificar_extraccion",
    "PARSER",
    lambda r: {"aceptados": len(r[0].model_dump(exclude_none=True)), "descartados": len(r[1])},
)
def verificar_extraccion(correo: str, propuestos: dict[str, str | None]) -> tuple[DatosSolicitud, list[str]]:
    """Acepta solo los valores que aparecen en el correo.

    Devuelve los datos aceptados (con el texto literal del correo y su posición) y la lista de
    campos descartados, con el valor que propuso el modelo.
    """
    aceptados: dict[str, ValorConFuente] = {}
    descartados: list[str] = []
    for campo, valor in propuestos.items():
        if campo not in CAMPOS:
            descartados.append(f"{campo}: campo no reconocido")
            continue
        if valor is None or not str(valor).strip():
            continue
        posicion = localizar(correo, campo, str(valor))
        if posicion is None:
            descartados.append(f"{campo}: «{valor}» no aparece en el correo")
            continue
        literal = correo[posicion[0] : posicion[1]]
        aceptados[campo] = ValorConFuente(valor=literal, fuente=Fuente(origen="correo", posicion=posicion))
    return DatosSolicitud(**aceptados), descartados
