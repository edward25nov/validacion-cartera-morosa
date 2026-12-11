# Asistente Multiagente para la Validación de Clientes en Cartera Morosa

Proyecto de la Maestría en Ciencia de Datos, Universidad Galileo, 2026.
Equipo: Brazil Abraham Batres Cruz · Jocelyn Abigail De León Ardón · Edward Alexander Gómez Ispanel.

Cuatro agentes orquestados con LangGraph (Receptor, Investigador, Dictaminador y Redactor) validan a un cliente de la lista interna de morosidad a partir de su nombre y NIT, clasifican el caso con las reglas del área y preparan el borrador de correo con la ficha de datos del cliente. La analista aprueba todo antes de usarlo: el sistema no envía correos ni escribe en sistemas internos.

> **Todos los datos de este repositorio son sintéticos.** No contiene información de ninguna entidad bancaria real.

## Estado

Funciona de punta a punta con **agentes reales**: las reglas de la analista (segunda ronda del levantamiento) y, donde ella no pudo responder, **supuestos del equipo** marcados y pendientes de validar ([D27](DECISIONES.md)). Los agentes de demostración siguen disponibles para mostrar el flujo sin datos. Decisiones: [`DECISIONES.md`](DECISIONES.md).

## Dónde está cada cosa

| Qué | Dónde |
|---|---|
| Reglas de la analista y supuestos del equipo | [`configs/reglas.yaml`](configs/reglas.yaml): cada regla cita su hoja y fila del levantamiento y su origen (`analista` o `supuesto_equipo`, [D27](DECISIONES.md)) |
| Plantillas de respuesta | [`configs/plantillas.yaml`](configs/plantillas.yaml) |
| Prompts del Receptor | [`configs/prompts/`](configs/prompts/) |
| Datos sintéticos | Generador: [`src/validacion/generador.py`](src/validacion/generador.py) (servicio `datos` o [`scripts/generar_datos.py`](scripts/generar_datos.py)), con semilla fija. Copia congelada de la evaluación: [`evaluacion/datos/`](evaluacion/datos/), con su [`MANIFIESTO.sha256`](evaluacion/datos/MANIFIESTO.sha256) ([D13](DECISIONES.md)) |
| Levantamiento con la analista | [`docs/levantamiento.md`](docs/levantamiento.md): qué tenía cada hoja y dónde quedó |
| Línea base (19 casos reales, 8.1 min por caso) | [`evaluacion/linea_base/`](evaluacion/linea_base/) |
| Medición piloto (10 ejecuciones, 1.68 min por caso) | [`evaluacion/medicion_piloto/`](evaluacion/medicion_piloto/) |
| Evaluación de 51 casos | [`evaluacion/casos.json`](evaluacion/casos.json) · [`scripts/evaluar.py`](scripts/evaluar.py) · resultados en [`docs/evaluacion/evaluacion_reglas.md`](docs/evaluacion/evaluacion_reglas.md) |
| Comparación de modelos | [`docs/evaluacion/comparacion_modelos.md`](docs/evaluacion/comparacion_modelos.md) con sus CSV y JSON · [`scripts/comparar_modelos.py`](scripts/comparar_modelos.py) · experimento de MLflow `comparacion-modelos-receptor` (en el MLflow donde se corrió; los resultados quedan versionados en `docs/evaluacion/`). Tres corridas: **seca**, prueba mínima para verificar que cada modelo responde; **completa**, la comparación entera; **final**, la completa con las llamadas que fallaron por límite de tasa repetidas. La decisión sale de la **final** |
| Bitácora | MLflow (http://localhost:5001) · extractos de casos en [`docs/bitacora/`](docs/bitacora/) |
| Decisiones de diseño | [`DECISIONES.md`](DECISIONES.md) |
| Guion de la demo | [`docs/DEMO.md`](docs/DEMO.md) |

## Arquitectura

**Producto.** Un solo `docker compose` levanta todo:

```mermaid
flowchart LR
  U["Analista<br/>(navegador)"] --> UI
  subgraph compose["docker compose"]
    UI["Interfaz Streamlit<br/>sin claves ni estado"] -->|"HTTP + X-API-Key"| API["API FastAPI<br/>/docs · X-API-Key · única que escribe"]
    API --> G["Agentes LangGraph<br/>+ SQLite (pausas)"]
    API --> ML["MLflow<br/>bitácora: trazas y runs"]
  end
  G -->|"la clave solo vive en la API"| M["Claude Haiku 5.5<br/>Anthropic u OpenRouter"]
```

**Agentes y pausas.** Los agentes van en azul y las pausas en las que decide la analista, en ámbar:

```mermaid
flowchart TD
  EJ["Ejecutivo<br/>correo + captura o texto del rechazo"] --> R["1. Receptor (LLM)<br/>extrae y clasifica; verificación literal"]
  R --> A0("#0 Analista<br/>confirma o corrige los datos")
  A0 -->|"caso válido"| I["2. Investigador<br/>Lista Gris · gestionadora · SAT simulada<br/>cada dato con archivo, hoja y fila"]
  A0 -.->|"fuera de la tarea u otra lista → X"| A1
  A0 -.->|"dato faltante o NIT inválido → pedir dato (P)"| RD
  I --> D["3. Dictaminador<br/>reglas en código, sin LLM<br/>T1–T6 · E · X · P"]
  D --> RD["4. Redactor<br/>plantillas de la analista"]
  D -.->|"E: sin borrador"| A1
  RD --> A1("#1 Analista<br/>aprueba, corrige, descarta o reclasifica")
  A1 -->|"T4 aprobado"| A2("#2 Verificación (solo T4)<br/>espera días; sobrevive reinicios")
  A2 -->|"finiquito válido T5 o fraudulento T6;<br/>cuenta cancelada T2 o pendiente T3"| D
  A1 -->|"aprobado"| FIN(["La analista copia el texto aprobado"])
  classDef agente fill:#1f6fb2,color:#fff,stroke:#0b3d6e
  classDef analista fill:#fff4d6,color:#4a3200,stroke:#c88600,stroke-width:2px
  class R,I,D,RD agente
  class A0,A1,A2 analista
```

El Investigador y el Dictaminador nunca ven el texto del correo. El sistema no envía correos ni escribe en sistemas del banco.

Diagrama del grafo generado desde el código (nodos y aristas reales): [`docs/arquitectura/grafo.md`](docs/arquitectura/grafo.md). Decisiones: [`DECISIONES.md`](DECISIONES.md).

## Stack

Python 3.13 · LangGraph · LangChain · Claude (API de Anthropic u OpenRouter) · FastAPI · MLflow (bitácora) · Streamlit · openpyxl · pytest · Docker Compose

## Desarrollo

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
ruff check . && pytest
```

Cada cambio entra por pull request revisado por otro integrante; GitHub Actions corre `ruff` y `pytest`.

## Cómo ejecutarlo

**Requisitos:** Docker Desktop (Mac o Windows) o Docker Engine (Linux) con **Docker Compose v2.24 o superior** (`docker compose version`). No hace falta instalar Python.

```bash
cp .env.example .env              # Windows (cmd): copy .env.example .env
# edita .env y pon UNA clave: ANTHROPIC_API_KEY u OPENROUTER_API_KEY (PROVEEDOR_LLM=auto elige sola)

docker compose run --rm --build datos   # genera los Excel sintéticos en datos/ (hace falta con AGENTES=real)
GIT_SHA=$(git rev-parse --short HEAD) docker compose up --build   # interfaz, API y bitácora (la versión va en las trazas)
```

| Servicio | URL | Qué es |
|---|---|---|
| app | http://localhost:8501 | Interfaz de la analista (Streamlit). Es cliente de la API: no tiene las claves del modelo ni el estado de los casos |
| mlflow | http://localhost:5001 | Bitácora: trazas por agente y por caso |
| api | http://localhost:8000/docs | API HTTP (FastAPI) con su documentación interactiva. Único proceso que corre el grafo y guarda los casos. Con `AGENTES=demo` (por defecto) usa agentes de demostración; con `AGENTES=real`, las reglas de la analista |

**API:** todos los endpoints salvo `/salud` piden el encabezado `X-API-Key` con el valor de `API_KEY` en `.env`. Con la clave de `.env.example` la API arranca, pero `/salud/detalle` avisa que hay que cambiarla.

| Endpoint | Qué hace |
|---|---|
| `GET /salud` | La API está viva (sin clave) |
| `GET /salud/detalle` | Estado de cada componente: checkpointer, MLflow, proveedor y modelo, agentes |
| `GET /casos` | Casos guardados con su pantalla pendiente o su tipo final |
| `POST /casos` | Ingresa un caso (multipart: correo, mensaje o captura) y lo corre hasta la primera pausa |
| `GET /casos/{caso_id}` | Estado del caso y su pantalla pendiente (#0, #1 o #2) |
| `POST /casos/{caso_id}/reanudar` | Responde la pantalla pendiente con su `interrupcion_id` |
| `GET /casos/{caso_id}/captura` | La captura del mensaje de denegación |
| `POST /casos/{caso_id}/registrar-run` | Registra en la bitácora el run de un caso terminado |

```
navegador → app (Streamlit) ──HTTP + X-API-Key──► api (FastAPI) → grafo LangGraph → Claude
                                                    ├─ SQLite de los casos (volumen estado_app)
                                                    └─ MLflow (trazas y runs)
```

Para desarrollar la interfaz fuera de Docker sin la API: `UI_BACKEND=local streamlit run src/validacion/app_streamlit.py` (el grafo corre dentro de Streamlit; solo para desarrollo y pruebas).

Los puertos se cambian en `.env` (`APP_PORT`, `API_PORT` y `MLFLOW_PORT`). MLflow usa el 5001 en el anfitrión porque en macOS el 5000 lo ocupa AirPlay. Los tres servicios se publican solo en `127.0.0.1`: no quedan visibles para otros equipos de la red (MLflow no tiene autenticación).

**Bitácora:** cada caso deja sus trazas en MLflow (http://localhost:5001). Extracto legible de un caso:

```bash
MLFLOW_TRACKING_URI=http://localhost:5001 MLFLOW_EXPERIMENTO=validacion-cartera-morosa \
  python scripts/extracto_bitacora.py <caso_id> --salida docs/bitacora/<caso_id>.md
```

```bash
docker compose run --rm --build tests   # ruff + pytest dentro del contenedor
docker compose down                     # detiene todo (agrega -v para borrar la bitácora y el estado)
```

**Capturas de ejemplo:** `datos/ejemplos/` tiene capturas sintéticas del mensaje de denegación (Lista Gris, Lista Negra, Lista de referencia, una ilegible y una con una orden inyectada) para probar la carga de imágenes en la pantalla de nuevo caso.

**Datos:** los Excel sintéticos de `datos/` no se versionan (`*.xlsx` está en `.gitignore` y `.dockerignore`), salvo la copia congelada de la evaluación en `evaluacion/datos/` ([D13](DECISIONES.md)). Se generan con semilla fija con el servicio `datos`, que monta `./datos` con escritura; la API los monta en solo lectura.

## Agentes de demostración y agentes reales

| `AGENTES` en `.env` | Qué usa | Necesita datos |
|---|---|---|
| `demo` (por defecto) | Investigador, Dictaminador y Redactor de **demostración**, con cinco clientes inventados en memoria. El modo queda fijo en `demo` | No |
| `real` | Las **reglas de la analista** (`configs/reglas.yaml`), sus plantillas (`configs/plantillas.yaml`) y las fuentes sintéticas de `datos/` | Sí |

Para usar los agentes reales:

```bash
# en .env: AGENTES=real
docker compose run --rm --build datos     # obligatorio la primera vez: genera la Lista Gris, la gestionadora y la SAT simulada
docker compose up -d --build
```

Si falta el paso de datos, **la API no arranca** y `docker compose logs api` lo explica: «AGENTES=real necesita las fuentes en /app/datos: … Genéralas con `docker compose run --rm --build datos`». Como la interfaz depende de la API, tampoco queda arriba hasta que se generan los datos.

Cada quien tiene **sus propios casos y su propia bitácora**: viven en volúmenes de Docker de su máquina (`estado_app` y `mlflow_datos`) y no se comparten entre máquinas.

### Modo y operador

Son **etiquetas de la bitácora**: sirven para separar las corridas en MLflow y **no cambian cómo decide el sistema**. Se eligen en la barra lateral de la interfaz.

| Etiqueta | Valor | Cuándo |
|---|---|---|
| `modo` | `operacion` | Uso normal; es el valor por defecto con agentes reales. La imagen de la captura **no** se guarda en MLflow |
| | `demo` | Obligatorio con `AGENTES=demo` (el selector queda bloqueado), para que las demos no se mezclen con la evaluación |
| | `evaluacion` | Corridas que entran al análisis (evaluación y medición de impacto) |
| `operador` | `equipo` · `analista` | Quién operó el caso |

Además, cada traza lleva etiquetas automáticas: `canal` (`ui` o `api`), `version` (el commit), `modelo`, `proveedor`, `agentes` y, con OpenRouter, `proveedor_inferencia`.

## Evaluación

`scripts/evaluar.py` corre los **51 casos** de `evaluacion/casos.json` con los agentes reales sobre los datos congelados de `evaluacion/datos/`. Necesita el entorno de Python de la sección [Desarrollo](#desarrollo); el modo `llm` usa además la clave del modelo del `.env`.

```bash
python scripts/evaluar.py                 # modo referencia: solo las reglas, sin modelo ni costo
python scripts/evaluar.py --modo llm      # con el Receptor real (Claude): de punta a punta; cuesta fracciones de centavo
```

Los resultados quedan en `evaluacion/resultados_<modo>.json`. Las cifras y su contexto (quién escribió los casos, qué casos dependen de supuestos) están en [`docs/evaluacion/evaluacion_reglas.md`](docs/evaluacion/evaluacion_reglas.md); la elección del modelo, en [`docs/evaluacion/comparacion_modelos.md`](docs/evaluacion/comparacion_modelos.md).

## Licencia

[MIT](LICENSE). Todos los datos del repositorio son sintéticos.
