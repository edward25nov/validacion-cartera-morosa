"""Normalización y validación del NIT guatemalteco.

El NIT es un cuerpo numérico seguido de un dígito verificador (0-9 o K). En los archivos llega
con guion (``1234567-8``), sin guion (``12345678``), con espacios o con la K en minúscula; todas
esas formas se llevan a la forma canónica ``CUERPO-DV`` (sin ceros a la izquierda en el cuerpo).

El dígito verificador se calcula con módulo 11: cada dígito del cuerpo, de derecha a izquierda,
se multiplica por 2, 3, 4, ...; el verificador es ``(11 - suma % 11) % 11`` y el valor 10 se
escribe ``K``.

Este módulo solo dice si un NIT está bien formado y si su dígito verificador cuadra. Qué hace el
sistema con un NIT inválido (pedir el dato, escalar o aceptarlo) lo decide el Receptor según las
reglas de la analista.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

# Hoja 1 del levantamiento: «5 a más dígitos», contando el dígito verificador.
MIN_CARACTERES = 5

_SEPARADORES = re.compile(r"[\s\-.]")
_FORMA = re.compile(r"^(\d+)([\dK])$")


class MotivoNIT(StrEnum):
    VACIO = "vacio"
    CARACTERES_INVALIDOS = "caracteres_invalidos"
    MUY_CORTO = "muy_corto"
    DIGITO_VERIFICADOR = "digito_verificador"
    CONSUMIDOR_FINAL = "consumidor_final"  # «C/F»: no identifica a nadie; hay que pedir el NIT real


@dataclass(frozen=True)
class ResultadoNIT:
    original: str
    normalizado: str | None  # forma canónica CUERPO-DV; None si no se pudo leer
    valido: bool
    motivo: MotivoNIT | None = None  # None cuando es válido
    esperado: str | None = None  # dígito verificador correcto, si el cuerpo se pudo leer


def calcular_digito_verificador(cuerpo: str) -> str:
    """Dígito verificador (``0``-``9`` o ``K``) de un cuerpo numérico."""
    if not cuerpo or not cuerpo.isdigit():
        raise ValueError(f"El cuerpo del NIT debe ser numérico: {cuerpo!r}")
    suma = sum(int(d) * peso for d, peso in zip(reversed(cuerpo), range(2, len(cuerpo) + 2), strict=True))
    dv = (11 - suma % 11) % 11
    return "K" if dv == 10 else str(dv)


def _partir(valor: object) -> tuple[str, str] | MotivoNIT:
    texto = "" if valor is None else str(valor)
    limpio = _SEPARADORES.sub("", texto).upper()
    if not limpio:
        return MotivoNIT.VACIO
    if limpio.replace("/", "") == "CF":
        return MotivoNIT.CONSUMIDOR_FINAL
    m = _FORMA.match(limpio)
    if not m:
        return MotivoNIT.CARACTERES_INVALIDOS
    if len(limpio) < MIN_CARACTERES:
        return MotivoNIT.MUY_CORTO
    cuerpo = m.group(1).lstrip("0") or "0"
    return cuerpo, m.group(2)


def normalizar_nit(valor: object) -> str | None:
    """Forma canónica ``CUERPO-DV`` o ``None`` si el texto no tiene forma de NIT.

    No valida el dígito verificador: un NIT mal digitado también se normaliza, para poder
    buscarlo y compararlo.
    """
    partes = _partir(valor)
    if isinstance(partes, MotivoNIT):
        return None
    cuerpo, dv = partes
    return f"{cuerpo}-{dv}"


def validar_nit(valor: object) -> ResultadoNIT:
    original = "" if valor is None else str(valor)
    partes = _partir(valor)
    if isinstance(partes, MotivoNIT):
        return ResultadoNIT(original, None, False, partes)
    cuerpo, dv = partes
    normalizado = f"{cuerpo}-{dv}"
    esperado = calcular_digito_verificador(cuerpo)
    if dv != esperado:
        return ResultadoNIT(original, normalizado, False, MotivoNIT.DIGITO_VERIFICADOR, esperado)
    return ResultadoNIT(original, normalizado, True, None, esperado)


def es_valido(valor: object) -> bool:
    return validar_nit(valor).valido


def mismo_nit(a: object, b: object) -> bool:
    """True si ambos textos representan el mismo NIT, aunque cambie el formato."""
    na, nb = normalizar_nit(a), normalizar_nit(b)
    return na is not None and na == nb
