"""Genera los datos sintéticos (semilla fija) desde los perfiles de evaluacion/casos.json.

    python scripts/generar_datos.py                       # datos/ (los usa la app con AGENTES=real)
    python scripts/generar_datos.py --salida evaluacion/datos --casos evaluacion/casos.json --congelar
    docker compose run --rm --build datos                 # lo mismo que la primera, en Docker

Con --congelar se escribe MANIFIESTO.sha256 (D13): las pruebas verifican esas huellas y que regenerar con la
semilla dé los mismos valores de celda (los bytes de un .xlsx cambian por la fecha de creación).
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from validacion.generador import SEMILLA, escribir, generar  # noqa: E402


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--salida", type=Path, default=RAIZ / "datos")
    args.add_argument("--semilla", type=int, default=SEMILLA)
    args.add_argument("--congelar", action="store_true", help="escribe MANIFIESTO.sha256 en la salida")
    args.add_argument(
        "--casos",
        type=Path,
        nargs="+",
        default=[RAIZ / "evaluacion" / "casos.json", RAIZ / "evaluacion" / "sesion_medicion.json"],
        help="archivos de casos cuyos clientes se generan (por defecto: evaluación y sesión de medición)",
    )
    a = args.parse_args()
    datos = generar(a.semilla, *a.casos)
    rutas = escribir(datos, a.salida)
    print(
        f"{len(datos.lista)} filas en la lista, {len(datos.gestionadora)} pagos, "
        f"{len(datos.sat)} en el padrón SAT y {len(datos.entradas)} entradas → {a.salida}"
    )
    if a.congelar:
        lineas = [
            f"{hashlib.sha256(r.read_bytes()).hexdigest()}  {r.relative_to(a.salida).as_posix()}"
            for r in rutas
        ]
        (a.salida / "MANIFIESTO.sha256").write_text("\n".join(sorted(lineas, key=lambda x: x[66:])) + "\n")
        print(f"Manifiesto: {a.salida / 'MANIFIESTO.sha256'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
