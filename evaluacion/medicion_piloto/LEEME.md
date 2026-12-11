# Medición piloto del tiempo por caso

Tiempo por caso **con el sistema**, de punta a punta, para compararlo con la línea base de la analista ([`../linea_base/`](../linea_base/)). Es una **prueba piloto exploratoria**, no un ahorro demostrado.

## Método

- **Métrica:** minutos por caso de punta a punta, con el mismo criterio de inicio y fin que la línea base (hoja 9 del levantamiento).
- **Quién:** un integrante del equipo, con casos sintéticos de [`../../datos/`](../../datos/) y el modelo real (Claude Haiku 5.5, `AGENTES=real`). La analista no estuvo disponible para operar el sistema.
- **Cuándo:** del 3 al 7 de diciembre de 2026, en tres contextos: la sesión de medición (`medicion`), el ensayo de la demostración (`ensayo`) y corridas de demostración (`demostracion`).
- **Dos fuentes de tiempo:**
  - **6 con cronómetro** (`cronometro`): 4 de la sesión de medición y 2 del ensayo.
  - **4 con la bitácora** (`bitacora`): la métrica `minutos_analista_total` del run del caso en MLflow (tiempo en pantalla desde abrir el caso hasta aprobarlo; [D19](../../DECISIONES.md)). No se cronometraron.
  - Donde hay las dos medidas, la bitácora da más que el cronómetro (por ejemplo, 3.86 contra 1.00 min), porque su reloj arranca al abrir la pantalla de nuevo caso. Por eso esos 4 tiempos son conservadores.
- **Exclusiones:** 3 corridas en las que una pantalla quedó abierta de 33 a 54 minutos durante una grabación (su tiempo no es de trabajo) y las corridas automáticas hechas para capturas y pruebas de gobernanza. Las 3 excluidas también dieron el resultado correcto.

## Archivo

[`ejecuciones.csv`](ejecuciones.csv), una fila por ejecución:

| Columna | Qué es |
|---|---|
| `caso` | Identificador del caso en la bitácora |
| `entrada` | Entrada sintética de `datos/entradas.json` (S1…, EV-T1-1, C5) o el tipo de solicitud si fue escrita a mano |
| `contexto` | `medicion` · `ensayo` · `demostracion` |
| `tipo` | Tipo final del caso (T4→T6: finiquito verificado como fraudulento) |
| `minutos` | Minutos de punta a punta |
| `fuente` | `cronometro` · `bitacora` |
| `fecha` | AAAA-MM-DD |
| `correcto` | El tipo final coincide con el esperado |

## Resultados

| | n | Media (min) | Mediana (min) | Rango |
|---|---|---|---|---|
| **Sistema** | 10 | **1.68** | **1.17** | 0.73 – 3.53 |
| Línea base (analista, 19 casos reales) | 19 | 8.1 | 7 | 2 – 20 |

| Tipo | Línea base (media, n) | Sistema (media, n) |
|---|---|---|
| T1 Homónimo | 12.8 (6) | 1.52 (4) |
| T2 Pago registrado | 7.5 (4) | 1.72 (2) |
| T4 → T6 Finiquito no válido | 7 (1, solo la recepción) | 2.79 (2) |
| X Fuera de la tarea | 2 (1) | 0.87 (2) |

- Las 10 ejecuciones salieron con el tipo esperado y quedaron por debajo de la meta de 4 minutos por caso.
- En S9 el operador reclasificó T4 → T6 en la revisión en lugar de registrar la verificación en la pausa #2: el tipo final es correcto, pero esa ejecución no midió el flujo de verificación. En `DEMO-FINIQUITO` el flujo completo, con la verificación en la pausa #2, tomó 3.53 min.

## Límites

- Dos fuentes de tiempo: 6 con cronómetro y 4 con la bitácora, que tiende a dar más.
- n = 10, sin prueba estadística; se reportan la mediana y el rango.
- El operador es del equipo: conoce el sistema (sesgo a favor) y no conoce el proceso manual como la analista. La entrada S4 se corrió en dos contextos.
- No se midieron T3 ni T5, así que no hay media ponderada con la mezcla real de la línea base.
- La SAT simulada responde en milisegundos; con el portal real el ahorro en T1 será menor.
- Datos sintéticos.
