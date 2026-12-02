# syntax=docker/dockerfile:1
# Imagen única con cuatro etapas: base (dependencias + código), app (Streamlit), api (FastAPI) y dev
# (pruebas y scripts).

FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src \
    GIT_PYTHON_REFRESH=quiet
WORKDIR /app
# Versión del código en las etiquetas de la bitácora: GIT_SHA=$(git rev-parse --short HEAD) docker compose build
ARG GIT_SHA=local
ENV GIT_SHA=${GIT_SHA}

# Usuario sin privilegios. /app/estado se crea y se le asigna ANTES de montar el volumen:
# un volumen nombrado vacío copia el dueño del directorio de la imagen, así el SQLite del
# checkpointer puede escribir.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/estado /app/datos \
    && chown app:app /app /app/estado /app/datos

# Primero las dependencias (capa que casi no cambia), después el código.
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY pyproject.toml ./
COPY configs ./configs
COPY src ./src


FROM base AS dev
# DejaVu: la fuente con la que se generan las capturas sintéticas (bytes idénticos en cualquier máquina).
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY requirements-dev.txt ./
RUN pip install -r requirements-dev.txt
COPY tests ./tests
COPY scripts ./scripts
COPY docs/arquitectura ./docs/arquitectura
COPY datos/ejemplos ./datos/ejemplos
COPY evaluacion ./evaluacion
USER app
CMD ["pytest", "-q"]


FROM base AS app
# Correos y capturas sintéticos de la demo (para scripts/verificar_demo.py): la interfaz no monta volúmenes.
COPY datos/ejemplos ./datos/ejemplos
USER app
EXPOSE 8501
CMD ["streamlit", "run", "src/validacion/app_streamlit.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--browser.gatherUsageStats=false"]


FROM base AS api
USER app
EXPOSE 8000
# Un solo worker: el checkpointer es un SQLite local (escalar requiere otro checkpointer, D26).
CMD ["uvicorn", "validacion.api.app:crear_app", "--factory", \
     "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
