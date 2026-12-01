"""Acceso a los casos para la interfaz (D26): por la API (``ClienteAPI``) o en el mismo proceso.

Las dos implementaciones cumplen el mismo ``Casos`` y una prueba de contrato corre el mismo recorrido
contra ambas. El backend se elige de forma explícita con ``UI_BACKEND``:

- ``api`` (por defecto, el del compose): la interfaz solo habla HTTP con la API; no tiene las claves
  del modelo ni el volumen de estado. Sin ``API_URL`` o ``API_KEY`` no arranca.
- ``local``: el grafo corre en el proceso de Streamlit. Solo para las pruebas y el desarrollo fuera
  de Docker. La API también usa ``ServicioLocal`` por dentro, así las reglas de ingreso (captura,
  identificador, finiquito) viven en un solo lugar.
"""

from __future__ import annotations

import copy
import os
import threading
import weakref
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any, Protocol

import httpx
from pydantic import TypeAdapter

from validacion import bitacora
from validacion.api.esquemas_api import (
    PANTALLA,
    ComponenteLLM,
    Interrupcion,
    PasoRespuesta,
    ResumenCaso,
    SaludDetalle,
)
from validacion.bitacora import metricas_del_caso
from validacion.esquemas import EstadoCaso, Finiquito, Solicitud
from validacion.servicio import Contexto, Paso, ServicioCasos, validar_caso_id
from validacion.ui.logica import sugerir_caso_id
from validacion.ui.recursos import Recursos, crear_recursos, estado_dir
from validacion.vision import (
    CapturaGrande,
    CapturaInvalida,
    cargar_captura_verificada,
    guardar_captura,
    preparar_imagen,
)

TIMEOUT_MODELO = 120.0  # iniciar y reanudar llaman al modelo
TIMEOUT_CONSULTA = 10.0

_ESTADO = TypeAdapter(EstadoCaso)


# ------------------------------------------------------------------ errores


class ErrorCasos(Exception):
    """Error esperado de un caso. ``codigo`` viaja en la respuesta de la API y el cliente lo recupera."""

    codigo = "error"


class EntradaInvalida(ErrorCasos, ValueError):
    codigo = "entrada_invalida"


class CasoInexistente(ErrorCasos):
    codigo = "caso_inexistente"


class CasoExistente(ErrorCasos):
    codigo = "caso_existente"


class SinPausa(ErrorCasos):
    codigo = "sin_pausa"


class PantallaVieja(ErrorCasos):
    """La respuesta es para una pantalla que ya cambió (doble clic, otra pestaña)."""

    codigo = "pantalla_vieja"


class CasoAbierto(ErrorCasos):
    codigo = "caso_abierto"


class BitacoraApagada(ErrorCasos):
    codigo = "bitacora_apagada"


class ApiNoDisponible(ErrorCasos):
    codigo = "api_no_disponible"


ERRORES: dict[str, type[Exception]] = {
    c.codigo: c
    for c in (
        EntradaInvalida,
        CasoInexistente,
        CasoExistente,
        SinPausa,
        PantallaVieja,
        CasoAbierto,
        BitacoraApagada,
        CapturaGrande,
        CapturaInvalida,
        ApiNoDisponible,
    )
}
ERRORES["captura_alterada"] = CapturaInvalida  # GET /captura: el sha256 no coincide


# ------------------------------------------------------------------ contrato


class Casos(Protocol):
    def componentes(self) -> SaludDetalle: ...

    def casos(self) -> list[ResumenCaso]: ...

    def interrupcion_pendiente(self, caso_id: str) -> tuple[str, dict[str, Any]] | None: ...

    def estado(self, caso_id: str) -> dict[str, Any]: ...

    def captura(self, caso_id: str) -> bytes | None: ...

    def iniciar(
        self,
        caso_id: str | None,
        correo: str,
        mensaje: str | None = None,
        captura: bytes | None = None,
        finiquito: Finiquito | None = None,
        modo: str = "operacion",
        operador: str = "equipo",
        segundos: float = 0.0,
    ) -> PasoRespuesta: ...

    def reanudar(
        self, caso_id: str, interrupcion_id: str, respuesta: Any, segundos: float = 0.0
    ) -> PasoRespuesta: ...

    def registrar_run(self, caso_id: str) -> bool: ...


def estado_tipado(valores: dict[str, Any]) -> dict[str, Any]:
    """Del JSON de la API a los mismos modelos Pydantic del estado del grafo."""
    return _ESTADO.validate_python(valores)


# ------------------------------------------------------------------ en el mismo proceso


class _Candado:
    """Envoltura para guardar el candado en un WeakValueDictionary (un Lock no admite weakref)."""

    __slots__ = ("lock", "__weakref__")

    def __init__(self) -> None:
        self.lock = threading.Lock()


class Candados:
    """Un candado por caso que desaparece solo cuando nadie lo usa: el diccionario no crece."""

    def __init__(self) -> None:
        self._guarda = threading.Lock()
        self._por_caso: weakref.WeakValueDictionary[str, _Candado] = weakref.WeakValueDictionary()

    @contextmanager
    def de(self, caso_id: str) -> Iterator[None]:
        with self._guarda:
            candado = self._por_caso.get(caso_id)
            if candado is None:
                candado = _Candado()
                self._por_caso[caso_id] = candado
        with candado.lock:  # la referencia fuerte vive mientras dura el bloque
            yield

    def __len__(self) -> int:
        return len(self._por_caso)


class ServicioLocal:
    """``Casos`` sobre ``ServicioCasos`` en el mismo proceso (lo usan la API y las pruebas)."""

    def __init__(self, recursos: Recursos, directorio: str, canal: str = "ui") -> None:
        self.recursos = recursos
        self.directorio = directorio
        self.canal = canal
        self.candados = Candados()

    def con_canal(self, canal: str) -> ServicioLocal:
        """Misma instancia lógica (mismos candados) con otra etiqueta de canal."""
        copia = copy.copy(self)
        copia.canal = canal
        return copia

    def _servicio(self, contexto: Contexto | None = None) -> ServicioCasos:
        r = self.recursos
        contexto = contexto or Contexto.desde_config(r.config, agentes=r.agentes)
        return ServicioCasos(r.grafo, contexto, r.precios, canal=self.canal)

    def _paso(self, serv: ServicioCasos, caso_id: str, paso: Paso) -> PasoRespuesta:
        interrupcion = self._interrupcion(serv, caso_id)
        return PasoRespuesta(
            caso_id=caso_id,
            estado="abierto" if interrupcion else "terminado",
            interrupcion=interrupcion,
            latencia_seg=paso.latencia_seg,
            trace_id=paso.trace_id,
            run_registrado=paso.run_registrado,
        )

    def interrupcion(self, caso_id: str) -> Interrupcion | None:
        return self._interrupcion(self._servicio(), caso_id)

    @staticmethod
    def _interrupcion(serv: ServicioCasos, caso_id: str) -> Interrupcion | None:
        pendiente = serv.interrupcion_pendiente(caso_id)
        if pendiente is None:
            return None
        id_, carga = pendiente
        return Interrupcion(id=id_, tipo=carga["tipo"], pantalla=PANTALLA[carga["tipo"]], carga=carga)

    # --------------------------------------------------------------

    def componentes(self) -> SaludDetalle:
        try:
            self.recursos.grafo.checkpointer.get_tuple({"configurable": {"thread_id": "__salud__"}})
            checkpointer = "ok"
        except Exception:  # noqa: BLE001 - se informa como componente caído
            checkpointer = "error"
        mlflow_estado = "apagada"
        if bitacora.activa():
            uri = os.getenv("MLFLOW_TRACKING_URI", "")
            mlflow_estado = "ok"
            if uri.startswith("http"):
                try:
                    httpx.get(f"{uri.rstrip('/')}/health", timeout=2).raise_for_status()
                except httpx.HTTPError:
                    mlflow_estado = "inalcanzable"
        degradado = checkpointer != "ok" or mlflow_estado == "inalcanzable"
        return SaludDetalle(
            estado="degradado" if degradado else "ok",
            version=os.getenv("GIT_SHA", "").strip() or "local",
            agentes=self.recursos.agentes,
            checkpointer=checkpointer,
            mlflow=mlflow_estado,
            llm=ComponenteLLM(
                proveedor=self.recursos.config.proveedor,
                modelo=self.recursos.config.modelo,
                con_clave=self.recursos.aviso_llm is None,
            ),
            clave_api_de_ejemplo=False,
        )

    def casos(self) -> list[ResumenCaso]:
        serv = self._servicio()
        resumen = []
        for caso_id in serv.casos():
            pausa = serv.pausa_pendiente(caso_id)
            tipo_final = None
            if pausa is None:
                tipo_final = metricas_del_caso(serv.estado(caso_id))[1].get("tipo_final") or None
            resumen.append(
                ResumenCaso(
                    caso_id=caso_id,
                    estado="abierto" if pausa else "terminado",
                    esperando=PANTALLA[pausa["tipo"]] if pausa else None,
                    tipo_espera=pausa["tipo"] if pausa else None,
                    tipo_final=tipo_final,
                )
            )
        return resumen

    def interrupcion_pendiente(self, caso_id: str) -> tuple[str, dict[str, Any]] | None:
        return self._servicio().interrupcion_pendiente(caso_id)

    def estado(self, caso_id: str) -> dict[str, Any]:
        valores = self._servicio().estado(caso_id)
        if not valores:
            raise CasoInexistente(f"No existe el caso {caso_id}")
        return valores

    def captura(self, caso_id: str) -> bytes | None:
        solicitud = self.estado(caso_id).get("solicitud")
        if not solicitud or not solicitud.captura_ruta:
            return None
        return cargar_captura_verificada(solicitud.captura_ruta, solicitud.captura_sha256)

    def iniciar(
        self,
        caso_id: str | None,
        correo: str,
        mensaje: str | None = None,
        captura: bytes | None = None,
        finiquito: Finiquito | None = None,
        modo: str = "operacion",
        operador: str = "equipo",
        segundos: float = 0.0,
    ) -> PasoRespuesta:
        if not correo or not correo.strip():
            raise EntradaInvalida("Pega el correo del ejecutivo.")
        r = self.recursos
        try:
            contexto = Contexto.desde_config(r.config, modo=modo, operador=operador, agentes=r.agentes)
        except ValueError as error:
            raise EntradaInvalida(str(error)) from error
        serv = self._servicio(contexto)
        imagen = preparar_imagen(captura) if captura is not None else None
        caso_id = caso_id or sugerir_caso_id(serv.casos())
        try:
            validar_caso_id(caso_id)
        except ValueError as error:
            raise EntradaInvalida(str(error)) from error
        with self.candados.de(caso_id):
            if serv.estado(caso_id):
                raise CasoExistente(f"Ya existe el caso {caso_id}")
            ruta = huella = None
            if imagen is not None:
                ruta, huella = guardar_captura(self.directorio, caso_id, imagen)
            solicitud = Solicitud(
                correo_original=correo,
                mensaje_denegacion=(mensaje or "").strip() or None,
                finiquito=finiquito,
                captura_ruta=ruta,
                captura_sha256=huella,
            )
            return self._paso(serv, caso_id, serv.iniciar(caso_id, solicitud, segundos))

    def reanudar(
        self, caso_id: str, interrupcion_id: str, respuesta: Any, segundos: float = 0.0
    ) -> PasoRespuesta:
        serv = self._servicio()
        with self.candados.de(caso_id):
            if not serv.estado(caso_id):
                raise CasoInexistente(f"No existe el caso {caso_id}")
            pendiente = serv.interrupcion_pendiente(caso_id)
            if pendiente is None:
                raise SinPausa(f"El caso {caso_id} no está esperando una respuesta")
            if pendiente[0] != interrupcion_id:
                raise PantallaVieja("La pantalla pendiente cambió: consulta el caso y responde con su id")
            return self._paso(serv, caso_id, serv.reanudar(caso_id, respuesta, segundos))

    def registrar_run(self, caso_id: str) -> bool:
        if not bitacora.activa():
            raise BitacoraApagada("La bitácora (MLflow) está apagada")
        serv = self._servicio()
        if not serv.estado(caso_id):
            raise CasoInexistente(f"No existe el caso {caso_id}")
        if serv.pausa_pendiente(caso_id) is not None:
            raise CasoAbierto(f"El caso {caso_id} sigue abierto: no tiene run")
        return serv.registrar_run(caso_id)


# ------------------------------------------------------------------ por HTTP


class ClienteAPI:
    """``Casos`` por HTTP. Convierte las respuestas de error de la API en las mismas excepciones."""

    def __init__(self, url: str, clave: str, canal: str = "ui", http: httpx.Client | None = None) -> None:
        """``http``: un cliente ya armado (las pruebas pasan el TestClient de la API)."""
        self._http = http or httpx.Client(base_url=url.rstrip("/"), timeout=TIMEOUT_CONSULTA)
        self._http.headers.update({"X-API-Key": clave, "X-Canal": canal})

    def _pedir(self, metodo: str, ruta: str, **kwargs: Any) -> httpx.Response:
        try:
            r = self._http.request(metodo, ruta, **kwargs)
        except httpx.TransportError as error:
            raise ApiNoDisponible(f"No se pudo conectar con la API ({type(error).__name__})") from error
        if r.status_code < 400:
            return r
        try:
            cuerpo = r.json()
        except ValueError:
            cuerpo = {}
        detalle = cuerpo.get("detail") if isinstance(cuerpo, dict) else None
        if r.status_code == 401:
            raise ApiNoDisponible("La API rechazó la clave (API_KEY)")
        clase = ERRORES.get(cuerpo.get("codigo", "") if isinstance(cuerpo, dict) else "")
        if clase is not None:
            raise clase(detalle if isinstance(detalle, str) else str(detalle))
        if r.status_code == 422:
            raise EntradaInvalida(str(detalle))
        raise ApiNoDisponible(f"La API respondió {r.status_code}")

    def _detalle(self, caso_id: str) -> dict[str, Any]:
        return self._pedir("GET", f"/casos/{caso_id}").json()

    def componentes(self) -> SaludDetalle:
        return SaludDetalle.model_validate(self._pedir("GET", "/salud/detalle").json())

    def casos(self) -> list[ResumenCaso]:
        return [ResumenCaso.model_validate(c) for c in self._pedir("GET", "/casos").json()]

    def interrupcion_pendiente(self, caso_id: str) -> tuple[str, dict[str, Any]] | None:
        interrupcion = self._detalle(caso_id)["interrupcion"]
        return (interrupcion["id"], interrupcion["carga"]) if interrupcion else None

    def estado(self, caso_id: str) -> dict[str, Any]:
        return estado_tipado(self._detalle(caso_id)["valores"])

    def captura(self, caso_id: str) -> bytes | None:
        try:
            return self._pedir("GET", f"/casos/{caso_id}/captura").content
        except CasoInexistente:
            return None

    def iniciar(
        self,
        caso_id: str | None,
        correo: str,
        mensaje: str | None = None,
        captura: bytes | None = None,
        finiquito: Finiquito | None = None,
        modo: str = "operacion",
        operador: str = "equipo",
        segundos: float = 0.0,
    ) -> PasoRespuesta:
        datos: dict[str, Any] = {
            "correo": correo,
            "modo": modo,
            "operador": operador,
            "segundos_pantalla": f"{segundos:.3f}",
        }
        if caso_id:
            datos["caso_id"] = caso_id
        if mensaje:
            datos["mensaje_denegacion"] = mensaje
        if finiquito is not None:
            datos["finiquito_emision"] = _fecha(finiquito.fecha_emision)
            datos["finiquito_cancelacion"] = _fecha(finiquito.fecha_cancelacion)
        archivos = {"captura": ("captura", captura, "application/octet-stream")} if captura else None
        r = self._pedir("POST", "/casos", data=datos, files=archivos, timeout=TIMEOUT_MODELO)
        return PasoRespuesta.model_validate(r.json())

    def reanudar(
        self, caso_id: str, interrupcion_id: str, respuesta: Any, segundos: float = 0.0
    ) -> PasoRespuesta:
        cuerpo = {"interrupcion_id": interrupcion_id, "respuesta": respuesta, "segundos_pantalla": segundos}
        r = self._pedir("POST", f"/casos/{caso_id}/reanudar", json=cuerpo, timeout=TIMEOUT_MODELO)
        return PasoRespuesta.model_validate(r.json())

    def registrar_run(self, caso_id: str) -> bool:
        return self._pedir("POST", f"/casos/{caso_id}/registrar-run", timeout=TIMEOUT_MODELO).json()["creado"]


def _fecha(valor: date) -> str:
    return valor.isoformat()


# ------------------------------------------------------------------ selección del backend


def crear_backend(canal: str = "ui") -> Casos:
    """El backend de la interfaz según ``UI_BACKEND`` (api por defecto; nunca se elige solo)."""
    from dotenv import load_dotenv

    load_dotenv()  # fuera de Docker; en el compose la app no tiene .env y todo viene de environment
    backend = (os.getenv("UI_BACKEND") or "api").strip().lower()
    if backend == "api":
        url, clave = os.getenv("API_URL", "").strip(), os.getenv("API_KEY", "").strip()
        if not url or not clave:
            raise RuntimeError(
                "UI_BACKEND=api necesita API_URL y API_KEY. Para correr el grafo dentro de la interfaz "
                "(solo pruebas o desarrollo) usa UI_BACKEND=local."
            )
        return ClienteAPI(url, clave, canal)
    if backend == "local":
        bitacora.activar()
        directorio = estado_dir()
        return ServicioLocal(crear_recursos(directorio, os.getenv("AGENTES", "demo")), directorio, canal)
    raise RuntimeError(f"UI_BACKEND={backend!r} no es válido: usa api o local")
