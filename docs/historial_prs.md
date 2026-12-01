# Historial de pull requests

Este repositorio se recreó el 1 de diciembre de 2026 con un único commit inicial que contiene el estado final de `main`. Aquí se conserva el resumen de los pull requests del repositorio anterior, en el orden en que se integraron. Cada PR tuvo un autor y una revisión antes de integrarse; las decisiones de diseño están en [`DECISIONES.md`](../DECISIONES.md).

## #1 · build + feat(nit): base del proyecto y validador de NIT

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

#### Qué incluye
- `pyproject.toml`, `requirements*.txt` y CI en GitHub Actions (`ruff check` + `pytest`) en cada PR.
- `src/validacion/nit.py`: normaliza el NIT a `CUERPO-DV` (acepta guion, sin guion, espacios, puntos, K minúscula y ceros a la izquierda) y valida el dígito verificador con módulo 11.
- 32 pruebas en `tests/test_nit.py`.

#### Qué NO incluye (bloqueado hasta la ronda 2 con la analista)
Motor de reglas, comparación de nombres, plantillas y generador de datos sintéticos.

#### Decisiones abiertas
- Mínimo de 5 caracteres contando el verificador (hoja 1 del levantamiento).
- Qué hacer con un NIT de dígito verificador inválido lo decide la pregunta #9 de la hoja 10; el módulo solo informa el motivo y el verificador esperado.

#### Cómo probar
```bash
pip install -r requirements-dev.txt && ruff check . && pytest
```

## #2 · build(docker): docker compose con app, mlflow, pruebas y datos

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

Depende de #1 (base = `feat/base-proyecto-nit`; GitHub lo cambia a `main` cuando se mergee #1).

#### Qué incluye
- `Dockerfile` multi-stage (`base` → `app` / `dev`) sobre `python:3.13-slim`, usuario sin privilegios, dependencias antes del código.
- `docker-compose.yml` (nombre fijo `validacion-cartera-morosa`):
  - `mlflow`: `ghcr.io/mlflow/mlflow:v3.17.2` (amd64 + arm64), SQLite + artefactos en el volumen `mlflow_datos`, puerto `${MLFLOW_PORT:-5001}`, healthcheck, `--allowed-hosts` para la red interna.
  - `app`: Streamlit en `${APP_PORT:-8501}`, `MLFLOW_TRACKING_URI=http://mlflow:5000`, volumen `estado_app` (checkpointer) y `./datos` en solo lectura.
  - `tests` (perfil): `ruff check . && pytest -q`.
  - `datos` (perfil): generador con `./datos` en escritura (por ahora un stub: el generador sigue bloqueado).
- CI: nuevo job `docker` (build, pruebas en contenedor, escritura en el volumen de estado).
- `*.xlsx` fuera del repo y de la imagen. `MLFLOW_EXPERIMENTO` como nombre del experimento.
- README «Cómo ejecutarlo» y detalles verificados en `DECISIONES.md` (D10).

#### Verificado en local (Mac M, Docker Compose v5.6.1)
- `docker compose run --rm --build tests` → 39 pruebas pasan.
- Usuario `app` escribe en `/app/estado`.
- `docker compose up`: app 200 en :8501, MLflow 200 en :5001.
- Desde el contenedor `app` se registra una traza en MLflow y sigue ahí tras `down`/`up`.
- Sin `--allowed-hosts`, MLflow 3 responde 403 «Invalid Host header» a la app: por eso el flag.

#### Cómo probar
```bash
cp .env.example .env
docker compose up --build
docker compose run --rm --build tests
```

## #3 · feat(grafo): esqueleto de LangGraph con gobernanza y 3 interrupciones

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

Depende de #2. Esqueleto del grafo con los 6 cambios del revisor y la decisión de Edward sobre la entrada (D14–D18). Sin reglas, nombres, plantillas ni LLM real: agentes inyectables. 106 pruebas (local y en Docker). Diagrama generado desde el código en docs/arquitectura/grafo.md.

## #4 · feat(fuentes): lectura genérica de los Excel con procedencia

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

Depende de #3. Lee lista, gestionadora (varios archivos por patrón) y padrón SAT simulado según configs/fuentes.yaml. Cada fila es un Registro con Fuente(archivo, hoja, fila). Valores como texto (fechas dd/mm/aaaa, enteros sin .0, ceros a la izquierda intactos). Búsqueda por NIT (cualquier formato) y por cuenta exacta. No interpreta estatus, comentarios ni nombres (bloqueados por la ronda 2). Encabezados de las 4 columnas del nombre: pendientes de la pregunta #3. 12 pruebas nuevas con Excel temporales y datos sintéticos.

## #5 · feat(bitacora): trazas por tramo, run por caso y tiempo de la analista

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

Implementa el diseño aprobado de la bitácora con los 3 ajustes del revisor (D19): minutos_analista_total en las 3 interrupciones con desglose y latencia del sistema; modo/operador; precios en configs/precios.yaml (vacíos hasta fijar el modelo: no se inventa costo). Casos abiertos sin run, reportables por la etiqueta estado. Extracto markdown por tramo (scripts/extracto_bitacora.py). D20 con la limitación de cuentas numéricas largas. 145 pruebas (3 de integración con MLflow sobre sqlite temporal), local y en Docker.

## #6 · feat(modelo): modelo y proveedor del LLM en un solo lugar (D6)

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

Decisión de Edward (D6): modelo.py con proveedor configurable (PROVEEDOR_LLM auto/anthropic/openrouter; Haiku 5.5 / Sonnet 5.5 / Opus 5.5; timeout 15 s, 1 reintento, esfuerzo low). Precios de ambos proveedores consultados el 25-nov-2026 (página oficial de Anthropic y API de modelos de OpenRouter). Costo por proveedor resuelto y etiqueta proveedor en trazas y runs. 25 pruebas sin red; prueba con el modelo real (marcador llm) que pasó con Anthropic, con su traza como evidencia en docs/bitacora/. 180 pruebas + 1 saltada sin clave en la CI.

## #7 · feat(bitacora): extracto resumido y versión por defecto

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

Detalle menor del revisor sobre #6 (GIT_SHA vacío → «local»; README con GIT_SHA=$(git rev-parse --short HEAD) docker compose …) y modo resumido del extracto aprobado: oculta Runnable* y *OutputParser, muestra nodos, PARSER/RETRIEVER/TOOL y CHAT_MODEL con columna de tokens; --completo para todo. 192 pruebas.

## #8 · feat(ui): interfaz de la analista, Receptor con Claude y agentes de demostración

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

Diseño aprobado con los 5 ajustes (pantalla A cronometrada y en minutos_ingreso; aviso de solo datos sintéticos; AGENTES=demo fuerza modo demo y etiqueta agentes=demo; un solo Aprobar con «Se enviará como»; días desde el T4 en la #2) + Receptor real (prompt versionado, 8 correos sintéticos con 2 inyecciones y 1 sin NIT: 8/8 con Claude Haiku 5.5, salidas congeladas para regresión sin red, respaldo a captura manual). Contexto fijo por caso en el estado. D21–D23. 231 pruebas + 9 con LLM real (pasan con Anthropic). Evidencia: docs/bitacora/caso_demo_t4_claude.md (T4 → T5 por la UI con Claude real y el MLflow del compose).

## #9 · feat(captura): visión sobre la captura del mensaje de denegación (D24)

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

Cascada captura → texto → pedir_dato; la imagen solo clasifica y transcribe (sin datos del cliente). Imagen fuera del checkpointer con sha256 verificado; PNG/JPG ≤5 MB redimensionada; artefacto en MLflow solo en demo/evaluación. 4 capturas sintéticas versionadas (pendiente #17). UI: carga en A; miniatura, transcripción corregible y aviso en #0. 255 pruebas + pruebas reales con Anthropic (4 capturas + caso con tokens y costo ≈0.00055 USD). Pendiente: verificación con OpenRouter (requiere autorización de Edward).

## #10 · fix(captura): capturas reproducibles, captura inyectada y corrida con OpenRouter

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

Seguimientos del revisor sobre #9: DejaVu instalada en la imagen dev y capturas generadas solo en Docker (bytes idénticos al regenerar; el script falla sin la fuente); 5.ª captura con instrucción inyectada (el modelo real la transcribe pero clasifica Lista Negra); pendiente #18 en la D24. Corrida única con OpenRouter autorizada por Edward: multimodal OK, anthropic/claude-haiku-5.5, 3211/307 tokens, 0.00047 USD vs 0.00055 USD por Anthropic. Evidencia en docs/bitacora/comparacion_openrouter_anthropic.md.

## #11 · docs: demo de punta a punta + OpenRouter sin respaldo

Abierto: 2026-11-25 · Integrado: 2026-11-25 · Rama base: `main`

Decisiones de Edward: (1) OpenRouter solo por Anthropic, allow_fallbacks=false (test del payload, D6). (2) Demo: docs/DEMO.md con 5 recorridos y sus correos en datos/ejemplos/demo/, dónde mirarlos en MLflow y cómo sacar el extracto; scripts/verificar_demo.py los recorre por la interfaz real dentro del contenedor. Verificado desde un clon limpio en un directorio temporal: 5/5 OK (incluido T4 tras restart de app), 12,568/1,413 tokens ≈ 0.002 USD; down -v al terminar. Pruebas nuevas de la carga de la captura por la UI (AppTest file_uploader). Pendiente: subir un archivo con un navegador real.

## #12 · chore: repositorio público con licencia MIT (D25) y referencias solo a la maestría

Abierto: 2026-12-01 · Integrado: 2026-12-01 · Rama base: `main`

#### Qué cambia
- `LICENSE`: MIT, a nombre de los tres integrantes del equipo.
- `README.md`: el proyecto se presenta como de la Maestría en Ciencia de Datos (Universidad Galileo) y se agrega la sección de licencia.
- El código, el compose, el CI y la documentación se refieren solo a la maestría (pedido de Edward). Se elimina `docs/PLAN.md`, la foto histórica del plan del 14-nov.
- `DECISIONES.md`: D25, que registra el repositorio público, la licencia y que Anthropic sigue como proveedor por defecto.

#### Revisión antes de publicar
- Ningún commit de ninguna rama contiene claves (`sk-ant-…`, `sk-or-v1-…`).
- Nunca se versionó un `.env`, `.xlsx` o `.docx`.
- El contenido del historial no tiene correos personales. **Omisión que encontró el revisor:** el primer commit (`ad6303e`) tiene el correo personal de Edward como autor y committer. Reescribirlo o no lo decide Edward.
- Los valores de ejemplo del levantamiento siguen en el historial (se reemplazaron en `705f905`). Edward confirmó que son ficticios.

Solo cambian comentarios, documentación y la licencia; ningún cambio de lógica (ruff OK, 258 pruebas verdes).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

## #13 · feat(api): API HTTP con FastAPI, fase A (D26)

Abierto: 2026-12-01 · Integrado: 2026-12-01 · Rama base: `chore/repo-publico-licencia`

Apilado sobre #12 (repositorio público y D25). Fase A de la D26: la API existe y se prueba, pero **todavía no comparte los casos con la interfaz**. La fase B, en otro PR, convierte a Streamlit en su cliente.

#### Qué agrega
- `src/validacion/api/`: FastAPI sobre `ServicioCasos`, sin tocar el grafo ni la gobernanza.
  - `GET /salud` (sin clave, solo `{"estado":"ok"}`) y `GET /salud/detalle`: checkpointer, MLflow, proveedor y modelo, agentes y si se usa la clave de ejemplo.
  - `GET /casos`, `POST /casos` (multipart), `GET /casos/{id}`, `POST /casos/{id}/reanudar` y `GET /casos/{id}/captura`.
  - Documentación interactiva en `/docs`, con ejemplos solo de demostración.
- **Seguridad:** `X-API-Key` obligatorio salvo en `/salud`, comparado en tiempo constante. Con `API_KEY` vacía la API no arranca; la clave de `.env.example` se acepta y se avisa. Puerto solo en loopback. Las respuestas no exponen rutas ni claves.
- **Errores:**
  - 422: sobre mal formado.
  - 200 con `carga.error`: respuesta que el caso no acepta.
  - 404: el caso no existe.
  - 409: caso repetido, caso sin pausa o `interrupcion_id` viejo.
  - 413: captura de más de 5 MB o petición de más de 6 MB, por `Content-Length` (sin él, 411).
  - 415: la captura no es PNG ni JPG.
- **Concurrencia:** un solo worker. Candado por caso en `WeakValueDictionary`, que no crece. `SqliteSaver` serializa sus propias escrituras.
- **Bitácora:** etiqueta `canal` (`ui` | `api`) por tramo, fijada con `X-Canal`.
- **Docker:** etapa `api` (uvicorn `--factory --workers 1`). Servicio `api` bajo el perfil `api`, con su propio volumen `estado_api` para no tener dos escritores del SQLite. `GIT_PYTHON_REFRESH=quiet` en la imagen base, que quita los avisos de git de MLflow.
- **CI:** el job docker levanta la API con `.env.example` y comprueba `/salud`, el 401, `/salud/detalle` y `/openapi.json`.
- `.env.example`: `API_KEY=cambia-esta-clave-local` y `API_PORT=8000`.
- Dependencias: fastapi 0.165.0, uvicorn 0.54.0, python-multipart 0.0.34 y httpx 0.28.1. Son las mismas versiones que ya instalaban MLflow, Streamlit y Anthropic, así que no se resuelve nada nuevo.

#### Verificación
- `ruff check .` OK. Local: 293 pruebas pasan y 15 se saltan (las del marcador `llm`). En la imagen de pruebas: 291 pasan y 17 se saltan; las 2 de más son las que leen el compose y `.env.example`, que no están en la imagen y corren en el job `pruebas`.
- 35 pruebas nuevas en `tests/test_api.py`: recorrido T2 completo, 422 contra 200 con error, 409 por id viejo, captura servida sin ruta y rechazada si cambió su sha256, límites 413 y 415, candados que no se acumulan, OpenAPI, puertos del compose solo en loopback y volúmenes separados.
- **En Docker con Claude real** (Haiku 5.5, Anthropic), caso `API-DEMO-A` por la API: el correo y la captura de demostración pasaron la #0 con la denegación de origen `captura`, salieron como T2 y se aprobaron hasta terminar. Quedaron 3 trazas con `canal=api` y el run registrado: 3,261 tokens de entrada y 300 de salida, ≈ **0.00048 USD**.
- No verificado: el paso nuevo del job docker solo correrá en GitHub Actions. Localmente no puedo reproducir `cp .env.example .env` sin pisar el `.env` real; la lógica de la clave de ejemplo está cubierta por pruebas.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

> Nota: este PR se integró en la rama intermedia `chore/repo-publico-licencia`; su contenido llegó a `main` con el #14.

## #14 · feat(api): llevar la API HTTP con FastAPI (fase A, D26) a main

Abierto: 2026-12-01 · Integrado: 2026-12-01 · Rama base: `main`

El PR #13 se mergeó en `chore/repo-publico-licencia` (su base apilada) y no en `main`, porque GitHub no cambió la base al mergear el #12. Este PR trae a `main` exactamente ese cambio: el commit `3b28077` más su merge `dad81a5`, ya revisados y aprobados en el #13.

- `git diff origin/main...feat/api-a-main` es idéntico al diff de `3b28077`: 12 archivos, 1006 inserciones y 5 eliminaciones. No hay cambios nuevos.
- Contenido: la API con FastAPI (fase A de la D26), sus pruebas, la etapa `api` del Dockerfile, el servicio `api` del compose bajo el perfil `api` y el paso del CI. El detalle está en el #13.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

## #15 · feat(ui): la interfaz pasa a ser cliente de la API (fase B, D26)

Abierto: 2026-12-01 · Integrado: 2026-12-01 · Rama base: `main`

> **Orden de merge:** primero el **#14** (lleva la API a `main`). Este PR apunta directo a `main`: mientras el #14 no esté mergeado, el diff también muestra el commit de la API (`3b28077`). Después del #14 quedan solo los 2 commits de este PR.

Segunda fase de la D26. Flujo: navegador → interfaz (Streamlit) → API (FastAPI) → grafo. La API es el único proceso que corre el grafo, guarda los casos y tiene las claves del modelo.

#### Qué cambia
- **`ui/casos.py`**, una capa común `Casos` con dos implementaciones:
  - `ClienteAPI` (httpx; timeouts de 120 s y 10 s);
  - `ServicioLocal` (en el mismo proceso), que la API usa por dentro, así las reglas de ingreso viven en un solo lugar.
  - El backend se elige de forma explícita con `UI_BACKEND`: `api` por defecto y no arranca sin `API_URL`/`API_KEY`; `local` solo para pruebas y desarrollo.
  - Los errores esperados viajan con un `codigo` y se convierten en las mismas excepciones del lado del cliente.
  - El estado se reconstruye tipado con `TypeAdapter(EstadoCaso)`.
- **Interfaz:**
  - Usa `Casos` en lugar del grafo.
  - Ante una respuesta para una pantalla que ya cambió, avisa y vuelve a dibujar.
  - Si la API no responde, muestra un error claro.
  - La captura viaja en el multipart y se muestra desde la API.
- **API:** `tipo_espera` en `GET /casos` (la barra lateral hace una sola llamada) y `POST /casos/{id}/registrar-run` (409 si el caso sigue abierto, 503 si la bitácora está apagada).
- **Compose (mínimo privilegio):**
  - `app` no tiene `.env`, claves del modelo, URI de MLflow ni volúmenes; solo `UI_BACKEND=api`, `API_URL`, `API_KEY` y `MLFLOW_PORT`.
  - `api` arranca por defecto y monta `estado_app`, así los casos anteriores se conservan. El volumen temporal de la fase A sale del compose.
  - Orden de arranque: mlflow → api → app, con `service_healthy`.
- **Demo:**
  - b) escala por **pagos parciales** en lugar de FRAUDE (regla aún abierta).
  - Recorrido nuevo f) **NIT inválido → pedir el dato**.
  - `verificar_demo.py` corre por la API y el resumen de costos pasa a `scripts/resumen_demo.py`, en el contenedor `api`.
- **CI:** el job docker levanta todo con `.env.example`, comprueba la API, la salud de la interfaz y que el contenedor de la interfaz no tenga las claves del modelo.

#### Verificación
- `ruff check .` OK. Local: 320 pruebas pasan y 15 se saltan (las del marcador `llm`).
- Pruebas nuevas:
  - `tests/test_casos.py`: contrato contra `ServicioLocal` y `ClienteAPI` (T2 con captura, respuesta inválida, pantalla vieja, T4→T5, pagos parciales, NIT inválido, errores, ida y vuelta del estado y selección del backend);
  - `tests/test_compose.py`: mínimo privilegio, dueño único del estado, orden de arranque y salud.
- **Docker con Claude Haiku 5.5 real (Anthropic):** `verificar_demo.py` en el contenedor de la interfaz dio 6 de 6 recorridos OK, incluido el reinicio de `api` y `app` con el T4 pendiente. 20 trazas con `canal=ui`; 14,592 tokens de entrada y 1,312 de salida ≈ **0.0021 USD**.
  - El contenedor de la interfaz solo tiene `API_KEY`, `API_URL`, `UI_BACKEND` y `MLFLOW_PORT` (más `GPG_KEY`, que trae la imagen base de Python).
  - El caso creado a mano el 25-nov siguió disponible.
  - No quedan avisos de git en los logs.
- **No verificado:** el recorrido a mano en el navegador.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
