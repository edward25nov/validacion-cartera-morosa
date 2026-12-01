"""Lectura genérica de las fuentes (lista de morosidad, archivos de la gestionadora y padrón SAT simulado).

Solo lee: no interpreta estatus, comentarios ni coincidencias de nombre (eso es del motor de reglas
y de ``nombres.py``). Cada fila se devuelve como ``Registro`` con su procedencia exacta
(archivo, hoja y fila de Excel) para que cualquier dato de un borrador se pueda rastrear.

Los valores se conservan como texto tal como se ven en el Excel: las fechas como ``dd/mm/aaaa`` y
los números enteros sin «.0», para no alterar NIT ni cuentas.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import yaml
from openpyxl import load_workbook

from validacion.bitacora import traza
from validacion.esquemas import Fuente, Registro
from validacion.nit import mismo_nit, normalizar_nit

ORIGENES = ("lista", "gestionadora", "sat")


class FuenteInvalida(ValueError):
    pass


@dataclass(frozen=True)
class ConfigFuente:
    archivos: list[str]
    columnas: dict[str, str]  # campo interno → encabezado exacto
    hoja: str | None = None
    opcionales: list[str] = field(default_factory=list)


def leer_configuracion(ruta: str | Path) -> dict[str, ConfigFuente]:
    datos = yaml.safe_load(Path(ruta).read_text(encoding="utf-8"))
    faltan = [o for o in ORIGENES if o not in datos]
    if faltan:
        raise FuenteInvalida(f"La configuración no define {faltan}")
    return {o: ConfigFuente(**datos[o]) for o in ORIGENES}


def _texto(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        valor = valor.date()
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def leer_tabla(ruta: str | Path, config: ConfigFuente, origen: str) -> list[Registro]:
    """Filas de un Excel como registros con procedencia. Falla si falta una columna obligatoria."""
    ruta = Path(ruta)
    libro = load_workbook(ruta, read_only=True, data_only=True)
    try:
        if config.hoja and config.hoja not in libro.sheetnames:
            raise FuenteInvalida(f"{ruta.name}: no existe la hoja {config.hoja!r} (hay {libro.sheetnames})")
        hoja = libro[config.hoja] if config.hoja else libro.worksheets[0]
        filas = hoja.iter_rows(values_only=True)
        encabezados = [_texto(c) for c in next(filas, ())]
        repetidos = sorted({e for e in encabezados if e and encabezados.count(e) > 1})
        if repetidos:
            raise FuenteInvalida(f"{ruta.name}: encabezados repetidos {repetidos}")
        indice = {nombre: i for i, nombre in enumerate(encabezados) if nombre}
        faltan = [
            enc
            for campo, enc in config.columnas.items()
            if enc not in indice and campo not in config.opcionales
        ]
        if faltan:
            raise FuenteInvalida(f"{ruta.name}: faltan las columnas {faltan}")
        registros = []
        for numero, fila in enumerate(filas, start=2):  # fila 1 = encabezados
            valores = {
                campo: _texto(fila[indice[enc]]) if enc in indice and indice[enc] < len(fila) else ""
                for campo, enc in config.columnas.items()
            }
            if not any(valores.values()):
                continue
            fuente = Fuente(origen=origen, archivo=ruta.name, hoja=hoja.title, fila=numero)
            registros.append(Registro(valores=valores, fuente=fuente))
        return registros
    finally:
        libro.close()


def _expandir(base: Path, patrones: Iterable[str]) -> list[Path]:
    rutas: list[Path] = []
    for patron in patrones:
        encontradas = sorted(base.glob(patron))
        if not encontradas:
            raise FuenteInvalida(f"No hay archivos que coincidan con {patron!r} en {base}")
        rutas.extend(encontradas)
    return rutas


@dataclass(frozen=True)
class Fuentes:
    lista: list[Registro]
    gestionadora: list[Registro]
    sat: list[Registro]

    @classmethod
    def cargar(cls, datos_dir: str | Path, config: dict[str, ConfigFuente]) -> Fuentes:
        base = Path(datos_dir)
        cargados = {
            origen: [r for ruta in _expandir(base, cfg.archivos) for r in leer_tabla(ruta, cfg, origen)]
            for origen, cfg in config.items()
        }
        return cls(**cargados)


@traza("buscar_por_nit", "RETRIEVER", lambda r: {"encontrados": len(r)})
def buscar_por_nit(registros: Iterable[Registro], nit: str) -> list[Registro]:
    """Registros cuyo NIT es el mismo aunque cambie el formato (guion, ceros, K minúscula)."""
    if normalizar_nit(nit) is None:
        return []
    return [r for r in registros if mismo_nit(r.valores.get("nit"), nit)]


def normalizar_cuenta(valor: object) -> str | None:
    """Solo los dígitos, sin ceros a la izquierda.

    La cuenta es texto («000» + 14 dígitos), pero si en algún archivo la celda viene numérica se
    pierden los ceros. Compararlas sin ceros evita un falso «sin pago registrado», que llevaría a
    pedirle el finiquito a alguien que ya pagó.
    """
    digitos = "".join(c for c in ("" if valor is None else str(valor)) if c.isdigit())
    return digitos.lstrip("0") or None


@traza("buscar_por_cuenta", "RETRIEVER", lambda r: {"encontrados": len(r)})
def buscar_por_cuenta(registros: Iterable[Registro], cuenta: str) -> list[Registro]:
    objetivo = normalizar_cuenta(cuenta)
    if objetivo is None:
        return []
    return [r for r in registros if normalizar_cuenta(r.valores.get("cuenta")) == objetivo]
