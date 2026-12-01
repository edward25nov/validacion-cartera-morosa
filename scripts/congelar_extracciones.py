"""Corre el Receptor real sobre los correos sintéticos y congela sus salidas para pruebas sin red.

    python scripts/congelar_extracciones.py      # usa PROVEEDOR_LLM / MODELO_LLM del .env

Cuesta unas fracciones de centavo. Regenerar solo cuando cambie el prompt o el modelo.
"""

from __future__ import annotations

import json
import sys
from datetime import date

from validacion.evaluacion_receptor import CONGELADAS, cargar_casos, diferencias, solicitud_de
from validacion.extractor import ExtraccionLLM, mensajes
from validacion.modelo import cargar_config, con_salida_estructurada, crear_llm


def main() -> int:
    config = cargar_config()
    llm = con_salida_estructurada(crear_llm(config=config), ExtraccionLLM)
    salidas, fallos = {}, 0
    for caso in cargar_casos():
        respuesta = llm.invoke(mensajes(solicitud_de(caso)))
        propuesta = respuesta["parsed"]
        if propuesta is None:
            print(f"{caso['id']}: sin salida legible ({respuesta.get('parsing_error')})", file=sys.stderr)
            fallos += 1
            continue
        salidas[caso["id"]] = propuesta.model_dump()
        problemas = diferencias(caso, propuesta.a_extraccion())
        fallos += bool(problemas)
        print(f"{caso['id']}: {'OK' if not problemas else problemas}")
    CONGELADAS.write_text(
        json.dumps(
            {
                "modelo": config.modelo,
                "proveedor": config.proveedor,
                "fecha": date.today().isoformat(),
                "salidas": salidas,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Salidas congeladas en {CONGELADAS} ({len(salidas)} casos, {fallos} con diferencias)")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
