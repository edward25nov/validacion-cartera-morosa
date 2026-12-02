# Evaluación de las reglas y del sistema (51 casos)

`scripts/evaluar.py` corre los 51 casos de `evaluacion/casos.json` con los agentes reales (Investigador, Dictaminador y Redactor de D27 y D28) sobre los datos sintéticos congelados de `evaluacion/datos/` (D13). Cada caso recorre el grafo como lo haría la analista sin cambiar nada: confirma la #0, aprueba la #1 y, si hay verificación, responde la #2.

## Antes de leer los números

- **Quién escribió los casos:** el mismo equipo que escribió las reglas. Para limitar el sesgo, los esperados se derivaron de las **hojas de la analista** y se fijaron en el repositorio **antes** del código del Dictaminador (commits `test(evaluacion)` anteriores a `feat(reglas)`). Aun así, no es una evaluación independiente.
- **Qué mide cada modo:**
  - **Referencia:** la extracción del correo y la lectura de la captura son las correctas (salen del generador). Prueba **solo las reglas**.
  - **LLM:** el Receptor real (Claude Haiku 5.5, Anthropic) lee el correo y la captura. Prueba el sistema **de punta a punta**, incluida la extracción.
- **Supuestos sin validar:** 9 de los 51 casos dependen de **supuestos del equipo** que la analista todavía no valida (D27: A 1, B 1, C 1, D 2, E 2, F 2). Por eso se reportan aparte.
- **Datos sintéticos:** los correos usan los textos de la analista (h10 #17), pero no son correos reales.

## Resultados

| Modo | Fecha | Total | Reglas de la analista (42) | Supuestos del equipo (9) | T1–T6 con reglas de la analista | Costo medido |
|---|---|---|---|---|---|---|
| Referencia | 1-dic-2026 | 51/51 | 42/42 | 9/9 | 28/28 | 0 (sin LLM) |
| LLM, corrida 1 | 1-dic-2026 | 51/51 | 42/42 | 9/9 | 28/28 | no medido (sin bitácora) |
| LLM, corrida 2 (con bitácora) | 1-dic-2026 | **50/51** | **41/42** | 9/9 | **27/28** | **0.016 USD** en total, **0.00031 USD por caso** (108,793 tokens de entrada y 10,182 de salida, 51 runs) |

- **Meta de la propuesta:** al menos 34 de 36 bien clasificados en los 6 tipos de dictamen (94 %). El subconjunto equivalente aquí son los 28 casos cuyo esperado final es T1–T6 y que dependen de reglas de la analista: 28/28 con la extracción de referencia y 27/28 y 28/28 en las dos corridas con LLM (96–100 %).
- **La falla de la corrida 2** (`EV-T1-3`, homónimo): el correo dice «Jorge S. Morales Quiej» y en esa corrida el modelo no extrajo el primer apellido. El sistema **no inventó nada**: pidió el dato faltante (pedir_dato) en lugar de dictaminar. La corrida 1 sí lo extrajo. La extracción con LLM no es determinista entre corridas, y por eso se reportan las dos. Las iniciales en el nombre quedan como mejora futura del prompt, igual que el «don Mario» de la comparación de modelos.
- **Tiempo:** el modo referencia tarda menos de 1 s para los 51 casos. Con LLM, entre 106 y 193 s, es decir, unos 2 a 4 s por caso, con 1 o 2 llamadas al modelo por caso.

## Discrepancias encontradas al implementar

Solo una: **`EV-PD-7`**, un DPI con formato inválido. Se esperaba pedir el dato y el sistema lo dejaba pasar. Revisado contra las hojas (h10 #5: los datos incorrectos se le piden al ejecutivo), el esperado era correcto. Se corrigió el Receptor, que ahora valida que el DPI tenga 13 dígitos; el esperado no se tocó.

## Reproducir

```bash
python scripts/evaluar.py                                    # referencia, sin costo
MLFLOW_TRACKING_URI=sqlite:///evaluacion-51.db python scripts/evaluar.py --modo llm   # con costo medido
```

El resultado de cada modo queda en `evaluacion/resultados_<modo>.json`, con las fallas y su detalle.
