"""API HTTP del asistente (D26): expone los casos sin cambiar el grafo ni su gobernanza.

Se levanta con la fábrica (un solo worker: el checkpointer es un SQLite local)::

    uvicorn validacion.api.app:crear_app --factory --workers 1

- Es el único proceso que escribe el estado de los casos: la interfaz es su cliente.
- Todo pide el encabezado ``X-API-Key`` salvo ``/salud``. La clave sale de ``API_KEY``; vacía o
  ausente, la API no arranca. La de ``.env.example`` se acepta, pero ``/salud/detalle`` y el log
  avisan que hay que cambiarla.
- ``X-Canal`` (``ui`` | ``api``, por defecto ``api``) va como etiqueta en las trazas de MLflow.
- La lógica de ingreso, los candados por caso y el control del id de la interrupción viven en
  ``ServicioLocal``; aquí solo se traduce HTTP ↔ Python y cada error esperado a su código.
"""

from __future__ import annotations

import logging
import os
import secrets
from datetime import date
from typing import Annotated, Literal

from fastapi import Body, Depends, FastAPI, File, Form, Header, HTTPException, Path, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from fastapi.security import APIKeyHeader

from validacion import bitacora
from validacion.api.esquemas_api import (
    DetalleCaso,
    ErrorApi,
    PasoRespuesta,
    Reanudacion,
    RegistroRun,
    ResumenCaso,
    Salud,
    SaludDetalle,
)
from validacion.esquemas import Finiquito
from validacion.ui.casos import (
    BitacoraApagada,
    CasoAbierto,
    CasoExistente,
    CasoInexistente,
    EntradaInvalida,
    ErrorCasos,
    PantallaVieja,
    ServicioLocal,
    SinPausa,
)
from validacion.ui.recursos import Recursos, crear_recursos, estado_dir
from validacion.vision import MAX_BYTES, CapturaGrande, CapturaInvalida

log = logging.getLogger(__name__)

CLAVE_EJEMPLO = "cambia-esta-clave-local"  # la de .env.example
MAX_CUERPO = 6 * 1024 * 1024  # una captura de 5 MB más el correo y los campos
MAX_CORREO = 20_000
MAX_MENSAJE = 5_000
PATRON_CASO = r"^[A-Za-z0-9_-]{1,64}$"  # mismo criterio que servicio.validar_caso_id

CasoId = Annotated[str, Path(pattern=PATRON_CASO, examples=["DEMO-A"])]
Canal = Annotated[Literal["ui", "api"], Header(alias="X-Canal")]

_clave = APIKeyHeader(name="X-API-Key", auto_error=False, description="Clave de la API (API_KEY en .env)")

ESTADO_HTTP: dict[type[Exception], int] = {
    EntradaInvalida: 422,
    CasoInexistente: 404,
    CasoExistente: 409,
    SinPausa: 409,
    PantallaVieja: 409,
    CasoAbierto: 409,
    BitacoraApagada: 503,
    CapturaGrande: 413,
    CapturaInvalida: 415,
}

_ERRORES = {401: {"model": ErrorApi, "description": "Falta X-API-Key o no es válida"}}


def _error(mensaje: str, codigo: str, estado: int) -> JSONResponse:
    return JSONResponse({"detail": mensaje, "codigo": codigo}, status_code=estado)


def _clave_configurada(api_key: str | None) -> str:
    if api_key is None:
        from dotenv import load_dotenv

        load_dotenv()  # fuera de Docker la clave viene del .env (no pisa las variables ya puestas)
        api_key = os.getenv("API_KEY", "")
    clave = api_key.strip()
    if not clave:
        raise RuntimeError("API_KEY vacía o ausente: ponla en .env (ver .env.example)")
    if clave == CLAVE_EJEMPLO:
        log.warning("La API usa la clave de ejemplo de .env.example: cámbiala en .env (API_KEY)")
    return clave


_EJEMPLOS_REANUDAR = {
    "confirmar": {
        "summary": "#0 · confirmar sin cambios",
        "value": {"interrupcion_id": "<id de la interrupción>", "respuesta": {"valores": {}}},
    },
    "corregir": {
        "summary": "#0 · corregir un dato",
        "value": {
            "interrupcion_id": "<id de la interrupción>",
            "respuesta": {"valores": {"nit": "5832107-1"}},
            "segundos_pantalla": 42.5,
        },
    },
    "aprobar": {
        "summary": "#1 · aprobar el borrador",
        "value": {"interrupcion_id": "<id de la interrupción>", "respuesta": {"decision": "aprobado"}},
    },
    "verificacion": {
        "summary": "#2 · resultado de la verificación",
        "value": {"interrupcion_id": "<id de la interrupción>", "respuesta": "valido"},
    },
    "invalida": {
        "summary": "Respuesta que el caso no acepta → 200 con «error»",
        "description": "Bien formada pero inválida para el caso: la misma pantalla regresa con "
        "`carga.error` y un id nuevo.",
        "value": {"interrupcion_id": "<id de la interrupción>", "respuesta": {"decision": "enviar_ya"}},
    },
}


def crear_app(
    recursos: Recursos | None = None,
    *,
    api_key: str | None = None,
    directorio_estado: str | None = None,
) -> FastAPI:
    """Arma la API. Sin ``recursos`` los crea del entorno (AGENTES, claves del LLM, MLflow)."""
    clave = _clave_configurada(api_key)
    directorio = directorio_estado or estado_dir()
    if recursos is None:
        bitacora.activar()
        recursos = crear_recursos(directorio, os.getenv("AGENTES", "demo"))
    local = ServicioLocal(recursos, directorio, canal="api")

    app = FastAPI(
        title="Validación de cartera morosa",
        version=os.getenv("GIT_SHA", "").strip() or "local",
        summary="Asistente multiagente con intervención humana. Todos los datos son sintéticos.",
        description=(
            "Cada caso avanza hasta una pausa (#0 confirmar la entrada, #1 revisión, #2 resultado de la "
            "verificación) y espera la respuesta de la analista en `/casos/{caso_id}/reanudar`. "
            "El sistema no envía correos ni escribe en sistemas internos. Los errores esperados traen "
            "`codigo` además de `detail`."
        ),
    )
    app.state.candados = local.candados

    @app.exception_handler(ErrorCasos)
    @app.exception_handler(CapturaInvalida)
    async def error_esperado(_request: Request, error: Exception) -> JSONResponse:
        estado = next(s for clase, s in ESTADO_HTTP.items() if isinstance(error, clase))
        return _error(str(error), error.codigo, estado)  # type: ignore[attr-defined]

    @app.exception_handler(HTTPException)
    async def error_http(_request: Request, error: HTTPException) -> JSONResponse:
        codigo = {401: "sin_clave", 411: "sin_largo", 413: "peticion_grande"}.get(error.status_code, "error")
        return _error(str(error.detail), codigo, error.status_code)

    def requiere_clave(recibida: Annotated[str | None, Depends(_clave)]) -> None:
        if not recibida or not secrets.compare_digest(recibida.encode(), clave.encode()):
            raise HTTPException(401, "Falta X-API-Key o no es válida")

    @app.middleware("http")
    async def limitar_cuerpo(request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH"):
            largo = request.headers.get("content-length")
            if largo is None:
                return _error("Falta Content-Length", "sin_largo", 411)
            if not largo.isdigit() or int(largo) > MAX_CUERPO:
                return _error("La petición supera 6 MB", "peticion_grande", 413)
        return await call_next(request)

    # ------------------------------------------------------------ salud

    @app.get("/salud", response_model=Salud, tags=["salud"], summary="¿Está viva la API?")
    def salud() -> Salud:
        return Salud()

    @app.get(
        "/salud/detalle",
        response_model=SaludDetalle,
        tags=["salud"],
        summary="Estado de cada componente",
        dependencies=[Depends(requiere_clave)],
        responses=_ERRORES,
    )
    def salud_detalle() -> SaludDetalle:
        return local.componentes().model_copy(update={"clave_api_de_ejemplo": clave == CLAVE_EJEMPLO})

    # ------------------------------------------------------------ casos

    protegidas = {"dependencies": [Depends(requiere_clave)], "tags": ["casos"]}

    @app.get(
        "/casos",
        response_model=list[ResumenCaso],
        summary="Casos guardados, del más reciente al más antiguo",
        responses=_ERRORES,
        **protegidas,
    )
    def listar(canal: Canal = "api") -> list[ResumenCaso]:
        return local.con_canal(canal).casos()

    @app.post(
        "/casos",
        response_model=PasoRespuesta,
        status_code=201,
        summary="Ingresar un caso y correrlo hasta la primera pausa",
        description="Multipart: el correo del ejecutivo y el mensaje de denegación (texto o captura "
        "PNG/JPG de hasta 5 MB). Solo datos sintéticos: el texto se envía a un proveedor externo de LLM.",
        responses={
            **_ERRORES,
            409: {"model": ErrorApi, "description": "Ya existe un caso con ese identificador"},
            413: {"model": ErrorApi, "description": "La captura supera 5 MB o la petición 6 MB"},
            415: {"model": ErrorApi, "description": "La captura no es PNG ni JPG"},
            422: {"description": "Campos inválidos (identificador, fechas del finiquito, largo del texto)"},
        },
        **protegidas,
    )
    def iniciar(
        correo: Annotated[str, Form(min_length=1, max_length=MAX_CORREO, description="Correo del ejecutivo")],
        caso_id: Annotated[str | None, Form(pattern=PATRON_CASO, description="Vacío: se sugiere uno")] = None,
        mensaje_denegacion: Annotated[str | None, Form(max_length=MAX_MENSAJE)] = None,
        captura: Annotated[UploadFile | None, File(description="Captura del mensaje de denegación")] = None,
        finiquito_emision: Annotated[date | None, Form()] = None,
        finiquito_cancelacion: Annotated[date | None, Form()] = None,
        modo: Annotated[Literal["operacion", "evaluacion", "demo"], Form()] = "operacion",
        operador: Annotated[Literal["equipo", "analista"], Form()] = "equipo",
        segundos_pantalla: Annotated[float, Form(ge=0, le=86_400)] = 0.0,
        canal: Canal = "api",
    ) -> PasoRespuesta:
        if (finiquito_emision is None) != (finiquito_cancelacion is None):
            raise EntradaInvalida("El finiquito necesita las dos fechas: emisión y cancelación")
        datos_captura = None
        if captura is not None and captura.filename:
            datos_captura = captura.file.read(MAX_BYTES + 1)
        finiquito = (
            Finiquito(fecha_emision=finiquito_emision, fecha_cancelacion=finiquito_cancelacion)
            if finiquito_emision
            else None
        )
        return local.con_canal(canal).iniciar(
            caso_id, correo, mensaje_denegacion, datos_captura, finiquito, modo, operador, segundos_pantalla
        )

    @app.get(
        "/casos/{caso_id}",
        response_model=DetalleCaso,
        summary="Estado del caso y su pantalla pendiente",
        responses={**_ERRORES, 404: {"model": ErrorApi, "description": "No existe el caso"}},
        **protegidas,
    )
    def detalle(caso_id: CasoId, canal: Canal = "api") -> DetalleCaso:
        casos = local.con_canal(canal)
        valores = casos.estado(caso_id)
        interrupcion = casos.interrupcion(caso_id)
        solicitud = valores.get("solicitud")
        publicos = jsonable_encoder(valores)
        if isinstance(publicos.get("solicitud"), dict):
            publicos["solicitud"].pop("captura_ruta", None)  # sin rutas del anfitrión
        return DetalleCaso(
            caso_id=caso_id,
            estado="abierto" if interrupcion else "terminado",
            interrupcion=interrupcion,
            tiene_captura=bool(solicitud and solicitud.captura_ruta),
            valores=publicos,
        )

    @app.post(
        "/casos/{caso_id}/reanudar",
        response_model=PasoRespuesta,
        summary="Responder la pantalla pendiente",
        description=(
            "Dos tipos de error distintos:\n\n"
            "- **422**: el sobre está mal formado (falta `respuesta` o `interrupcion_id`, tipos "
            "equivocados, campos de más).\n"
            "- **200 con `interrupcion.carga.error`**: el sobre es correcto pero el caso no acepta la "
            "respuesta; la misma pantalla regresa con el motivo y un id nuevo."
        ),
        responses={
            **_ERRORES,
            404: {"model": ErrorApi, "description": "No existe el caso"},
            409: {
                "model": ErrorApi,
                "description": "El caso no espera respuesta o el id no es el de la pantalla pendiente",
            },
        },
        **protegidas,
    )
    def reanudar(
        caso_id: CasoId,
        cuerpo: Annotated[Reanudacion, Body(openapi_examples=_EJEMPLOS_REANUDAR)],
        canal: Canal = "api",
    ) -> PasoRespuesta:
        return local.con_canal(canal).reanudar(
            caso_id, cuerpo.interrupcion_id, cuerpo.respuesta, cuerpo.segundos_pantalla
        )

    @app.post(
        "/casos/{caso_id}/registrar-run",
        response_model=RegistroRun,
        summary="Registrar el run de un caso terminado en la bitácora (idempotente)",
        responses={
            **_ERRORES,
            404: {"model": ErrorApi, "description": "No existe el caso"},
            409: {"model": ErrorApi, "description": "El caso sigue abierto"},
            503: {"model": ErrorApi, "description": "La bitácora (MLflow) está apagada"},
        },
        **protegidas,
    )
    def registrar_run(caso_id: CasoId, canal: Canal = "api") -> RegistroRun:
        return RegistroRun(creado=local.con_canal(canal).registrar_run(caso_id))

    @app.get(
        "/casos/{caso_id}/captura",
        summary="Captura del mensaje de denegación (PNG)",
        response_class=Response,
        responses={
            **_ERRORES,
            200: {"content": {"image/png": {}}, "description": "La captura tal como se guardó"},
            404: {"model": ErrorApi, "description": "No existe el caso o no tiene captura"},
            409: {"model": ErrorApi, "description": "La captura cambió desde que se guardó (sha256)"},
        },
        **protegidas,
    )
    def captura(caso_id: CasoId, canal: Canal = "api") -> Response:
        try:
            datos = local.con_canal(canal).captura(caso_id)
        except CapturaInvalida as error:
            return _error(str(error), "captura_alterada", 409)
        if datos is None:
            raise CasoInexistente(f"El caso {caso_id} no tiene captura")
        return Response(datos, media_type="image/png")

    return app
