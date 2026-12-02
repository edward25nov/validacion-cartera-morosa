"""Dictaminador real: el árbol de ``configs/reglas.yaml`` en Python, sin LLM (D3) y sin ver el correo (D17).

Orden (hoja 3 y segunda ronda): verificación del finiquito → identidad (NIT, nombre, SAT simulado) →
gestionadora **por cuenta** → comentarios. Cada dictamen lleva los ids de las reglas aplicadas; la
descripción, la fuente en las hojas y el origen (regla de la analista o supuesto del equipo, D27) salen del
YAML y van en la justificación, para que la analista vea cuándo decide un supuesto.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml

from validacion.esquemas import (
    CuentaDictamen,
    DatosSolicitud,
    Dictamen,
    Evidencia,
    Registro,
    ResumenEscalamiento,
    TipoCaso,
    ValorConFuente,
)
from validacion.fuentes import normalizar_cuenta
from validacion.investigador import leer_fecha, nombre_consultado
from validacion.nit import mismo_nit
from validacion.nombres import CANDIDATO, nombre_completo_coincide, normalizar

RUTA_REGLAS = Path(__file__).resolve().parents[2] / "configs" / "reglas.yaml"
PAGADA = frozenset({"PAGADO", "CANCELADO"})  # h10 #6: cancelado = pagado

Dictaminar = Callable[[DatosSolicitud, Evidencia, str | None], Dictamen]


@dataclass(frozen=True)
class Regla:
    id: str
    resultado: str
    descripcion: str
    fuente: str
    origen: str  # analista | supuesto_equipo (D27)
    supuesto: str | None = None  # letra del supuesto del equipo (A–F)
    motivo_verificacion: str | None = None  # T4: finiquito | fraude
    dato_faltante: str | None = None  # P: qué se le pide al ejecutivo

    def cita(self) -> str:
        if self.origen == "supuesto_equipo":
            return f"{self.fuente}; supuesto {self.supuesto} del equipo, pendiente de validar con la analista"
        return f"{self.fuente}; regla de la analista"


def cargar_reglas(ruta: Path = RUTA_REGLAS) -> dict[str, Regla]:
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))["reglas"]
    return {rid: Regla(id=rid, **campos) for rid, campos in datos.items()}


def _valor(registro: Registro, campo: str) -> ValorConFuente:
    return ValorConFuente(
        valor=str(registro.valores.get(campo) or ""),
        fuente=registro.fuente.model_copy(update={"columna": campo}),
    )


def _digitos(texto: str | None) -> str:
    return "".join(c for c in (texto or "") if c.isdigit())


def crear_dictaminar(ruta: Path = RUTA_REGLAS) -> Dictaminar:
    reglas = cargar_reglas(ruta)

    def dictamen(
        rid: str,
        previas: list[str],
        evidencia_e: list[ValorConFuente] | None = None,
        cuentas: list[CuentaDictamen] | None = None,
    ) -> Dictamen:
        regla = reglas[rid]
        aplicadas = [*previas, rid]
        justificacion = f"{regla.descripcion} ({regla.cita()})"
        tipo = TipoCaso(regla.resultado)
        resumen = None
        if tipo is TipoCaso.E:
            resumen = ResumenEscalamiento(motivo=justificacion, reglas=aplicadas, evidencia=evidencia_e or [])
        return Dictamen(
            tipo=tipo,
            reglas_aplicadas=aplicadas,
            justificacion=justificacion,
            cuentas=cuentas or [],
            resumen_escalamiento=resumen,
            motivo_verificacion=regla.motivo_verificacion,
            dato_faltante=regla.dato_faltante,
            supuestos=sorted({reglas[r].supuesto for r in aplicadas if reglas[r].supuesto}),
        )

    def identidad(datos: DatosSolicitud, ev: Evidencia) -> tuple[list[Registro] | Dictamen, list[str]]:
        """Las filas de la lista que son de la misma persona, o el dictamen si la identidad lo resuelve."""
        consultado = nombre_consultado(datos)
        if ev.registros_lista:
            if any(c.nivel in CANDIDATO for c in ev.coincidencias_nombre):
                return ev.registros_lista, ["ID-NIT-Y-NOMBRE"]
            if ev.sat and nombre_completo_coincide(ev.sat.valores.get("nombre_completo"), consultado):
                return ev.registros_lista, ["ID-NIT-NOMBRE-SAT"]
            pruebas = [datos.nit] if datos.nit else []
            pruebas += [_valor(r, "primer_nombre") for r in ev.registros_lista[:1]]
            pruebas += [_valor(r, "primer_apellido") for r in ev.registros_lista[:1]]
            return dictamen("ID-NIT-NOMBRE-CONTRADICTORIO", [], pruebas), []
        candidatos = [c for c in ev.coincidencias_nombre if c.nivel in CANDIDATO]
        if not candidatos:
            return dictamen("ID-NO-APARECE", []), []
        nit_candidato = candidatos[0].registro.valores.get("nit")
        filas = [c.registro for c in candidatos if mismo_nit(c.registro.valores.get("nit"), nit_candidato)]
        pruebas = [_valor(filas[0], "nit")]
        if ev.sat is None:
            return dictamen("ID-SAT-SIN-REGISTRO", [], pruebas), []
        if "FALLECID" in normalizar(ev.sat.valores.get("estado")):
            return dictamen("ID-FALLECIDO", [], [*pruebas, _valor(ev.sat, "estado")]), []
        if datos.dpi is None and datos.fecha_nacimiento is None:
            return dictamen("ID-SIN-DPI-FECHA", [], pruebas), []
        comparaciones = []
        if datos.dpi is not None:
            comparaciones.append(_digitos(datos.dpi.valor) == _digitos(ev.sat.valores.get("dpi")))
        if datos.fecha_nacimiento is not None:
            mia = leer_fecha(datos.fecha_nacimiento.valor)
            comparaciones.append(
                mia is not None and mia == leer_fecha(ev.sat.valores.get("fecha_nacimiento"))
            )
        if all(comparaciones):
            return filas, ["ID-OTRO-NIT"]
        if not any(comparaciones):
            return dictamen("ID-HOMONIMO", []), []
        return dictamen("ID-SAT-CONTRADICTORIO", [], [*pruebas, _valor(ev.sat, "dpi")]), []

    def dictaminar(datos: DatosSolicitud, ev: Evidencia, verificacion: str | None) -> Dictamen:
        resultado, previas = identidad(datos, ev)
        if isinstance(resultado, Dictamen):
            return resultado
        filas = resultado
        cuentas = {normalizar_cuenta(r.valores["cuenta"]): r for r in filas}
        pagos_de = {
            c: [p for p in ev.pagos if normalizar_cuenta(p.valores.get("cuenta")) == c] for c in cuentas
        }
        pendientes = [
            r
            for c, r in cuentas.items()
            if not any(normalizar(p.valores.get("estatus")) in PAGADA for p in pagos_de[c])
        ]
        detalle = [
            CuentaDictamen(
                cuenta=_valor(r, "cuenta"),
                estado="pendiente",
                anio_ingreso=_anio(r),
            )
            for r in pendientes
        ]
        if verificacion is not None:
            rid = {
                "valido": "V-T5",
                "fraudulento": "V-T6",
                "cancelada": "V-FRAUDE-CANCELADA",
                "pendiente": "V-FRAUDE-PENDIENTE",
            }[verificacion]
            cancelada = rid == "V-FRAUDE-CANCELADA"
            return dictamen(rid, previas, cuentas=[] if cancelada else detalle)

        comentarios = {c.tipo for c in ev.comentarios}
        if "fallecido" in comentarios:
            return dictamen("ID-FALLECIDO", previas, [_valor(filas[0], "comentarios")])
        fraude = [
            p
            for pagos in pagos_de.values()
            for p in pagos
            if normalizar(p.valores.get("estatus")) == "FRAUDE"
        ]
        if fraude:  # supuesto A: el procedimiento de h10 #6; con finiquito, h10 #12 (T6)
            rid = "GE-FRAUDE-FINIQUITO" if ev.finiquito is not None else "GE-FRAUDE"
            return dictamen(rid, previas, [_valor(p, "estatus") for p in fraude], cuentas=detalle)
        nit_lista = filas[0].valores.get("nit")
        otro_nit = [
            p for pagos in pagos_de.values() for p in pagos if not mismo_nit(p.valores.get("nit"), nit_lista)
        ]
        if otro_nit:
            return dictamen(
                "GE-NIT-DISTINTO", previas, [_valor(filas[0], "nit"), *(_valor(p, "nit") for p in otro_nit)]
            )
        if pendientes and "pagado" in comentarios:
            return dictamen("GE-COMENTARIO-PAGADO", previas, [_valor(filas[0], "comentarios")])
        if pendientes and "presento_finiquito" in comentarios:
            return dictamen("GE-COMENTARIO-FINIQUITO", previas, [_valor(filas[0], "comentarios")])
        if not pendientes:
            return dictamen("GE-TODAS-PAGADAS", previas)
        if ev.finiquito is not None:
            return dictamen("GE-FINIQUITO", previas, cuentas=detalle)
        return dictamen("GE-PENDIENTES", previas, cuentas=detalle)

    return dictaminar


def _anio(registro: Registro) -> ValorConFuente | None:
    fecha = leer_fecha(registro.valores.get("fecha_ingreso"))
    if fecha is None:
        return None
    return ValorConFuente(
        valor=str(fecha.year), fuente=registro.fuente.model_copy(update={"columna": "fecha_ingreso"})
    )
