"""Lectura genérica de fuentes con Excel temporales (sin datos reales)."""

from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import Workbook

from validacion.fuentes import (
    ConfigFuente,
    FuenteInvalida,
    Fuentes,
    buscar_por_cuenta,
    buscar_por_nit,
    leer_configuracion,
    leer_tabla,
)

RAIZ = Path(__file__).resolve().parents[1]
CFG_LISTA = ConfigFuente(
    archivos=["lista.xlsx"],
    columnas={
        "fecha_ingreso": "Fecha de ingreso",
        "nombre": "Nombre",
        "nit": "NIT",
        "cuenta": "Cuenta",
        "comentarios": "Comentarios",
    },
    opcionales=["comentarios"],
)


def _excel(ruta: Path, encabezados: list[str], filas: list[list], hoja: str = "Hoja1") -> Path:
    libro = Workbook()
    ws = libro.active
    ws.title = hoja
    ws.append(encabezados)
    for fila in filas:
        ws.append(fila)
    libro.save(ruta)
    return ruta


@pytest.fixture
def lista(tmp_path):
    return _excel(
        tmp_path / "lista.xlsx",
        ["Fecha de ingreso", "Nombre", "NIT", "Cuenta", "Comentarios", "Columna extra"],
        [
            [datetime(2019, 3, 15), "Ana Pérez", "4521873-0", "00041275903386214", None, "x"],
            [None, None, None, None, None, None],  # fila vacía: se omite
            [datetime(2020, 1, 2), "Luis Gómez", 45218730, 41275903386215.0, "PAGADO 07/06/2021", ""],
        ],
    )


class TestLeerTabla:
    def test_registros_con_procedencia_exacta(self, lista):
        registros = leer_tabla(lista, CFG_LISTA, "lista")
        assert len(registros) == 2
        primero, tercero = registros
        assert primero.fuente.archivo == "lista.xlsx" and primero.fuente.hoja == "Hoja1"
        assert primero.fuente.fila == 2 and tercero.fuente.fila == 4  # la fila vacía cuenta en Excel
        assert primero.fuente.origen == "lista"

    def test_valores_como_texto_sin_alterar(self, lista):
        primero, tercero = leer_tabla(lista, CFG_LISTA, "lista")
        assert primero.valores["fecha_ingreso"] == "15/03/2019"
        assert primero.valores["cuenta"] == "00041275903386214"  # ceros a la izquierda intactos
        assert tercero.valores["nit"] == "45218730"  # número en el Excel, sin «.0»
        assert tercero.valores["cuenta"] == "41275903386215"
        assert primero.valores["comentarios"] == "" and tercero.valores["comentarios"] == "PAGADO 07/06/2021"

    def test_columnas_extra_se_ignoran(self, lista):
        assert "Columna extra" not in leer_tabla(lista, CFG_LISTA, "lista")[0].valores

    def test_falta_columna_obligatoria(self, tmp_path):
        ruta = _excel(tmp_path / "lista.xlsx", ["Fecha de ingreso", "Nombre", "Cuenta"], [])
        with pytest.raises(FuenteInvalida, match="NIT"):
            leer_tabla(ruta, CFG_LISTA, "lista")

    def test_columna_opcional_ausente(self, tmp_path):
        ruta = _excel(
            tmp_path / "lista.xlsx", ["Fecha de ingreso", "Nombre", "NIT", "Cuenta"], [["", "A", "1", "2"]]
        )
        assert leer_tabla(ruta, CFG_LISTA, "lista")[0].valores["comentarios"] == ""

    def test_hoja_por_nombre(self, tmp_path):
        ruta = _excel(
            tmp_path / "lista.xlsx",
            ["Fecha de ingreso", "Nombre", "NIT", "Cuenta"],
            [["", "A", "1", "2"]],
            hoja="Datos",
        )
        cfg = ConfigFuente(archivos=[], columnas=CFG_LISTA.columnas, hoja="Datos", opcionales=["comentarios"])
        assert leer_tabla(ruta, cfg, "lista")[0].fuente.hoja == "Datos"


def test_hoja_inexistente(tmp_path):
    ruta = _excel(tmp_path / "lista.xlsx", ["NIT"], [])
    cfg = ConfigFuente(archivos=[], columnas={"nit": "NIT"}, hoja="Datos")
    with pytest.raises(FuenteInvalida, match="Datos"):
        leer_tabla(ruta, cfg, "lista")


def test_encabezados_repetidos(tmp_path):
    ruta = _excel(tmp_path / "lista.xlsx", ["NIT", "Nombre", "NIT"], [])
    with pytest.raises(FuenteInvalida, match="repetidos"):
        leer_tabla(ruta, ConfigFuente(archivos=[], columnas={"nit": "NIT"}), "lista")


class TestBusquedas:
    def test_por_nit_con_distinto_formato(self, lista):
        registros = leer_tabla(lista, CFG_LISTA, "lista")
        encontrados = buscar_por_nit(registros, "4521873-0")
        assert [r.fuente.fila for r in encontrados] == [2, 4]  # «4521873-0» y 45218730 son el mismo

    def test_por_nit_ilegible_no_devuelve_nada(self, lista):
        assert buscar_por_nit(leer_tabla(lista, CFG_LISTA, "lista"), "C/F") == []

    def test_por_cuenta_exacta(self, lista):
        registros = leer_tabla(lista, CFG_LISTA, "lista")
        assert [r.fuente.fila for r in buscar_por_cuenta(registros, "00041275903386214")] == [2]
        # Una celda numérica pierde los ceros a la izquierda: sigue siendo la misma cuenta.
        assert [r.fuente.fila for r in buscar_por_cuenta(registros, "41275903386214")] == [2]
        assert buscar_por_cuenta(registros, "00041275903386299") == []
        assert buscar_por_cuenta(registros, "sin cuenta") == []

    def test_cuenta_numerica_y_cuenta_texto_coinciden(self, tmp_path):
        ruta = _excel(
            tmp_path / "gest.xlsx",
            ["Fecha de ingreso", "Nombre", "NIT", "Cuenta"],
            [["", "A", "4521873-0", 41275903386214]],  # celda numérica: sin los «000»
        )
        registros = leer_tabla(ruta, CFG_LISTA, "gestionadora")
        assert registros[0].valores["cuenta"] == "41275903386214"
        assert len(buscar_por_cuenta(registros, "00041275903386214")) == 1


class TestCargar:
    def test_configuracion_del_repositorio_es_valida(self):
        config = leer_configuracion(RAIZ / "configs" / "fuentes.yaml")
        assert set(config) == {"lista", "gestionadora", "sat"}
        assert config["gestionadora"].archivos == ["sinteticos/gestionadora_*.xlsx"]

    def test_varios_archivos_de_la_gestionadora(self, tmp_path):
        enc = ["Fecha de ingreso", "Nombre", "NIT", "Cuenta"]
        _excel(tmp_path / "lista.xlsx", enc, [["", "A", "4521873-0", "1"]])
        _excel(tmp_path / "gest_1.xlsx", enc, [["", "A", "4521873-0", "1"]])
        _excel(tmp_path / "gest_2.xlsx", enc, [["", "B", "2", "2"], ["", "C", "3", "3"]])
        _excel(tmp_path / "padron.xlsx", enc, [])
        cfg = {
            "lista": ConfigFuente(["lista.xlsx"], CFG_LISTA.columnas, opcionales=["comentarios"]),
            "gestionadora": ConfigFuente(["gest_*.xlsx"], CFG_LISTA.columnas, opcionales=["comentarios"]),
            "sat": ConfigFuente(["padron.xlsx"], CFG_LISTA.columnas, opcionales=["comentarios"]),
        }
        f = Fuentes.cargar(tmp_path, cfg)
        assert len(f.lista) == 1 and len(f.gestionadora) == 3 and f.sat == []
        assert {r.fuente.archivo for r in f.gestionadora} == {"gest_1.xlsx", "gest_2.xlsx"}
        assert all(r.fuente.origen == "gestionadora" for r in f.gestionadora)

    def test_patron_sin_archivos_falla(self, tmp_path):
        cfg = {
            o: ConfigFuente(["no_existe_*.xlsx"], CFG_LISTA.columnas)
            for o in ("lista", "gestionadora", "sat")
        }
        with pytest.raises(FuenteInvalida, match="no_existe"):
            Fuentes.cargar(tmp_path, cfg)
