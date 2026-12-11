# Registro de línea base

Tiempo por caso **sin el sistema**, cronometrado por la analista en su operación diaria del 23 al 27 de noviembre de 2026 (hoja 9 del levantamiento, [`docs/levantamiento.md`](../../docs/levantamiento.md)). Una fila por caso atendido. **Sin datos del cliente.**

| Columna | Valores |
|---|---|
| `fecha` | AAAA-MM-DD |
| `codigo_tipo` | T1 Homónimo · T2 Pago registrado · T3 Sin pago registrado · T4 Recepción de finiquito · T5 Finiquito válido · T6 Finiquito fraudulento · E Escalamiento · X Fuera de la tarea / otra lista |
| `minutos` | De inicio a fin del caso, en minutos |
| `uso_portal_sat` | si / no |
| `uso_archivos_pagos` | si / no |
| `origen` | `real` (operación diaria) · `sintetico_manual` (caso sintético resuelto a mano) · `sistema` (con el asistente) |

## Contenido de `registro_analista.csv`

- Los **19 casos con origen `real`** de la hoja 9, copiados solo en estas seis columnas.
- Quedan fuera la fila de ejemplo de la hoja (16-nov) y **3 casos anotados de memoria** (origen `real_recordado` en la hoja), porque no se cronometraron al momento.

| | n | Media (min) | Mediana (min) |
|---|---|---|---|
| **Total** | 19 | **8.1** | **7** |
| T1 Homónimo | 6 | 12.8 | 13 |
| T2 Pago registrado | 4 | 7.5 | 7.5 |
| T3 Sin pago registrado | 6 | 5.7 | 5 |
| T4 Recepción de finiquito | 1 | 7 | 7 |
| T5 Finiquito válido | 1 | 4 | 4 |
| X Fuera de la tarea / otra lista | 1 | 2 | 2 |
| Con consulta al portal de la SAT | 10 | 10.4 | |
| Sin consulta a la SAT | 9 | 5.6 | |

Con 25 a 35 casos por semana, la media equivale a 3.4 – 4.7 horas semanales (estimación, no medición). La comparación con el sistema está en [`../medicion_piloto/`](../medicion_piloto/).
