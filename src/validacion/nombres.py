"""Comparación de nombres por componente (hoja 4 del levantamiento y h10 #2 y #3).

El nombre **solo trae candidatos**: quién es la misma persona lo deciden el NIT o el DPI y la fecha de
nacimiento de la SAT (h10 #2). Niveles:

- ``exacta``: los cuatro componentes iguales sin importar mayúsculas ni tildes (h4 Ej.).
- ``parcial``: primer nombre y primer apellido iguales y, en el resto, falta un componente (h4 #2, #3),
  hay una inicial (h4 #5) o un error de digitación de una o dos letras (h4 #6). «Depende del NIT/DPI».
- ``orden_distinto``: los apellidos invertidos. Para la analista es **otra persona** (h4 #1, h10 #2).
- ``distinta``: todo lo demás.

El apellido de casada no está en la lista (h10 #3): si viene en el correo, no se compara.
La comparación sigue el orden de búsqueda de la analista: primer nombre, primer apellido, segundo
apellido y segundo nombre (hoja 3).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

Nivel = Literal["exacta", "parcial", "orden_distinto", "distinta"]
CANDIDATO: frozenset[str] = frozenset({"exacta", "parcial"})
COMPONENTES = ("primer_nombre", "primer_apellido", "segundo_apellido", "segundo_nombre")
SIMILITUD_DIGITACION = 0.8  # «Alvarado» contra «Alvardo» = 0.93; «Ruiz» contra «Ruth» = 0.5


def normalizar(texto: str | None) -> str:
    """Mayúsculas, sin tildes, sin puntos y con un solo espacio. «José.» → «JOSE»."""
    if not texto:
        return ""
    sin_tilde = "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))
    return " ".join(sin_tilde.replace(".", " ").upper().split())


@dataclass(frozen=True)
class Nombre:
    primer_nombre: str = ""
    segundo_nombre: str = ""
    primer_apellido: str = ""
    segundo_apellido: str = ""

    @classmethod
    def de(cls, **partes: str | None) -> Nombre:
        return cls(**{c: normalizar(partes.get(c)) for c in COMPONENTES})

    def completo(self) -> str:
        partes = (self.primer_nombre, self.segundo_nombre, self.primer_apellido, self.segundo_apellido)
        return " ".join(p for p in partes if p)


def _compatibles(a: str, b: str) -> tuple[bool, str]:
    """Dos componentes son compatibles si son iguales, si falta uno, si uno es la inicial del otro o
    si difieren en un error de digitación. Devuelve el motivo para el detalle de la coincidencia."""
    if a == b:
        return True, ""
    if not a or not b:
        return True, "falta"
    if len(a) == 1 and b.startswith(a) or len(b) == 1 and a.startswith(b):
        return True, "inicial"
    if SequenceMatcher(None, a, b).ratio() >= SIMILITUD_DIGITACION:
        return True, "digitacion"
    return False, ""


def comparar(lista: Nombre, consultado: Nombre) -> tuple[Nivel, str]:
    """(nivel, detalle) de la coincidencia entre el nombre de la lista y el consultado."""
    if lista == consultado and lista.primer_nombre:
        return "exacta", ""
    invertidos = (
        lista.segundo_apellido
        and consultado.segundo_apellido
        and lista.primer_apellido == consultado.segundo_apellido
        and lista.segundo_apellido == consultado.primer_apellido
        and lista.primer_apellido != lista.segundo_apellido
    )
    if invertidos and lista.primer_nombre == consultado.primer_nombre:
        return "orden_distinto", "apellidos en distinto orden: otra persona (h4 #1)"
    if not lista.primer_nombre or lista.primer_nombre != consultado.primer_nombre:
        return "distinta", ""
    if lista.primer_apellido != consultado.primer_apellido:
        ok, motivo = _compatibles(lista.primer_apellido, consultado.primer_apellido)
        if not ok or motivo != "digitacion":
            return "distinta", ""
    detalles = []
    for componente in ("primer_apellido", "segundo_apellido", "segundo_nombre"):
        ok, motivo = _compatibles(getattr(lista, componente), getattr(consultado, componente))
        if not ok:
            return "distinta", ""
        if motivo:
            detalles.append(f"{componente.replace('_', ' ')}: {motivo}")
    return "parcial", "; ".join(detalles) + " → depende del NIT/DPI (h10 #2)"


def nombre_completo_coincide(completo_sat: str | None, consultado: Nombre) -> bool:
    """El padrón de la SAT trae el nombre completo en un solo campo: se compara por palabras en orden,
    tolerando que al consultado le falte un componente."""
    sat = normalizar(completo_sat).split()
    pedidas = consultado.completo().split()
    if not sat or not pedidas:
        return False
    i = 0
    for palabra in pedidas:
        while i < len(sat) and sat[i] != palabra:
            i += 1
        if i == len(sat):
            return False
        i += 1
    return True
