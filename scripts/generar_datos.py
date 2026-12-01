"""Genera los Excel sintéticos en datos/ (lista de morosidad, gestionadora y padrón SAT simulado).

Pendiente: el generador está bloqueado hasta que la analista responda la ronda 2 de preguntas
(estatus CANCELADO, columna del apellido de casada, fecha de pago con estatus FRAUDE).
Por ahora solo existe el mecanismo para correrlo con `docker compose run --rm --build datos`.
"""

import sys

if __name__ == "__main__":
    print("Generador de datos sintéticos aún no implementado (pendiente de la ronda 2).", file=sys.stderr)
    sys.exit(2)
