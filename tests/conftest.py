"""Configuración común de las pruebas.

MLflow exporta las trazas en segundo plano por defecto. Las pruebas no lo necesitan y, con exportación
asíncrona, el proceso puede quedarse varios minutos vaciando la cola al salir. Se apaga ANTES de que
cualquier prueba importe MLflow, así las trazas se escriben en el momento y las pruebas son deterministas.
"""

import os

os.environ.setdefault("MLFLOW_ENABLE_ASYNC_TRACE_LOGGING", "false")
