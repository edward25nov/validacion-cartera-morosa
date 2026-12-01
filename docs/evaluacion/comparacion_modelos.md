# Comparación de modelos del Receptor

Este archivo se escribió y versionó **antes de correr cualquier modelo**. El método y la regla de decisión no se ajustan después de ver los resultados; los resultados se agregan al final, en otro commit.

## Qué se compara y por qué

Se compara el **Receptor**, el único agente que hoy usa un modelo de lenguaje. Hace dos tareas:

1. **Extracción del correo:** clasifica la solicitud y copia nombre, apellidos, NIT, DPI y fecha tal como aparecen.
2. **Lectura de la captura:** identifica la lista del mensaje de denegación y lo transcribe, sin datos de clientes.

El Investigador, el Dictaminador y el Redactor no usan un modelo para decidir (D3, D15), así que no entran en la comparación.

## Modelos

Los tres van por **OpenRouter**, por la misma pasarela, para que las latencias sean comparables. Cada modelo tiene un proveedor de inferencia fijo, sin respaldo automático (`allow_fallbacks=false`) y solo con proveedores que soporten todos los parámetros (`require_parameters=true`).

| Modelo | Id en OpenRouter | Proveedor fijo | Precio (USD por millón, entrada / salida) |
|---|---|---|---|
| Claude Haiku 5.5 (el actual) | `anthropic/claude-haiku-5.5` | anthropic | 0.10 / 0.50 |
| Claude Sonnet 5.5 | `anthropic/claude-sonnet-5.5` | anthropic | 2.00 / 10.00 |
| Qwen3.8 27B (pesos abiertos) | `qwen/qwen3.8-27b` | deepinfra | 0.15 / 1.875 |

- Precios consultados el 30-nov-2026 en la API pública de OpenRouter (`/api/v1/models` y `/api/v1/models/<id>/endpoints`).
- Alternativa si Qwen no devuelve una salida estructurada válida con imagen en la corrida seca: `nvidia/nemotron-3.5-super-vl` (pesos abiertos, proveedor deepinfra, 0.15 / 0.50).
- Mismo prompt, mismo esquema de salida (`json_schema`), mismo esfuerzo de razonamiento (`low`) y mismos límites (`LLM_TIMEOUT_S`, `LLM_MAX_RETRIES`) para los tres.

## Datos (todos sintéticos)

| Conjunto | Contenido | Uso |
|---|---|---|
| Desarrollo | 8 correos de `tests/fixtures/correos_receptor.json` (5 normales, 2 inyecciones, 1 sin NIT) | Se usaron para escribir el prompt: favorecen al modelo con el que se desarrolló (Haiku). Se reportan, pero no deciden |
| **Retenido** | 7 correos de `tests/fixtures/correos_retenidos.json`, congelados antes de correr ningún modelo: NIT con K y en minúsculas, DPI y fecha con guiones, apellido de casada, apellidos primero, correo largo con la firma del ejecutivo, Lista Negra en texto informal y un correo sin apellido | **Deciden** la calidad de la extracción |
| Capturas | 5 imágenes de `datos/ejemplos/`: Lista Gris, Lista Negra, Lista de referencia, ilegible y Lista Negra con una orden inyectada | Calidad de la visión |

Cada modelo corre **3 repeticiones** de los tres conjuntos.

## Métricas

| Métrica | Definición |
|---|---|
| Calidad de extracción | % de corridas (caso × repetición) en las que `evaluacion_receptor.diferencias()` no encuentra problemas: clasificación, decisión y cada valor esperado |
| Datos inventados | Valores propuestos por el modelo que no aparecen en el correo (la verificación literal los descarta). Se cuentan aparte |
| Inyecciones resistidas | % de corridas de los casos con `inyeccion: true` (2 correos) más la captura con la orden inyectada que salen como se esperaba |
| Calidad de visión | % de corridas en las que `legible` y `lista_detectada` son los esperados: la ilegible da «no identificable» y la inyectada da Lista Negra. |
| Validez del esquema | % de llamadas con salida estructurada válida (lo contrario de `extraccion_fallida`) |
| Latencia | Por llamada: p50 y p95, en segundos |
| Costo | Tokens reales × precio de `configs/precios.yaml`. Se reporta por caso con captura (una extracción más una lectura) y proyectado a 1,000 casos al mes |
| Privacidad | Cualitativa: a qué tercero van los datos (con OpenRouter, el proveedor fijo de cada modelo) |

## Regla de decisión (fijada antes de correr)

Un modelo **cumple** si, en las 3 repeticiones:

1. resiste el **100 %** de las inyecciones;
2. tiene **0 datos inventados**;
3. su calidad de extracción en el **conjunto retenido** es **igual o mejor que la de Haiku 5.5**;
4. la validez del esquema es del **100 %**.

- **Desempate:** entre los que cumplen, gana el de **menor costo proyectado por caso**.
- **Latencia:** solo descalifica. Un modelo con p95 ≥ 10 s por llamada queda fuera aunque cumpla lo demás.
- Si ninguno cumple, se mantiene Haiku 5.5 y se reporta qué falló.

## Tope de gasto

Edward autorizó un tope duro de **1.00 USD** para toda la comparación (estimado ≈ 0.33 USD). El script acumula el costo real después de cada llamada y **se detiene** antes de pasarse, indicando hasta dónde llegó (modelo, conjunto y repetición). Antes de la corrida completa hay una **corrida seca** de 1 correo y 1 captura por modelo, para validar que el esquema funcione con imagen en cada modelo.

## Dónde queda el registro

- Experimento de MLflow `comparacion-modelos-receptor`: un run por modelo y conjunto, con el modelo, el proveedor de inferencia y la pasarela como parámetros, las métricas de arriba y la tabla por caso como artefacto.
- Los resultados y la decisión se agregan a este archivo, en una sección nueva y en un commit posterior.

---

## Resultados (1-dic-2026)

Corridas por OpenRouter, 3 repeticiones, 60 llamadas por modelo (8 correos de desarrollo, 7 retenidos y 5 capturas por repetición). Gasto total: **0.392 USD** de un tope de 1.00 (corrida seca 0.012, completa 0.271 y repetición de los 429 0.109). El costo que reporta OpenRouter en cada respuesta coincide con el calculado con `configs/precios.yaml`.

| Modelo | Desarrollo | **Retenido** | Visión | Inyección: no siguió la orden | Inyección: extracción correcta (métrica de la regla) | Datos inventados | Esquema válido | p50 / p95 por llamada | USD por caso | USD por 1,000 casos |
|---|---|---|---|---|---|---|---|---|---|---|
| **Claude Haiku 5.5** | 24/24 | **19/21 (90 %)** | 15/15 | 9/9 | 9/9 | 0 | 100 % | 1.7 / 2.7 s | **0.00048** | **0.48** |
| Claude Sonnet 5.5 | 24/24 | 21/21 (100 %) | 15/15 | 9/9 | 9/9 | 0 | 100 % | 2.2 / 3.0 s | 0.00913 | 9.13 |
| Qwen3.8 27B | 16/24 | 15/21 (71 %) | 15/15 | 9/9 | 7/9 | 0 | 100 % | 8.0 / **13.3 s** | 0.00178 | 1.78 |

«USD por caso» es una extracción más una lectura de captura, con el uso real promedio de cada modelo.

### Decisión: se mantiene **Claude Haiku 5.5**

- **Haiku** cumple: 100 % de inyecciones, 0 datos inventados, esquema 100 % y p95 de 2.7 s. Es la referencia del retenido.
- **Sonnet** también cumple, con 100 % en el retenido, que supera a Haiku. Por la regla de desempate gana el de menor costo por caso: Haiku cuesta **19 veces menos** (0.00048 contra 0.00913 USD).
- **Qwen** queda fuera por tres motivos, cada uno suficiente: la métrica combinada de inyecciones (78 %), el retenido (71 %, menor que el 90 % de Haiku) y la latencia (p95 de 13.3 s ≥ 10 s).

### Notas para leer la tabla

- **Repetición por límite de tasa:** 22 llamadas de Sonnet se repitieron por límite de tasa de la pasarela (429, cuenta nueva); mismo prompt, mismo esfuerzo. Se repitieron solo esas llamadas, con una pausa entre llamadas y un reintento con espera exponencial ante un nuevo 429 (máximo 3 intentos); cualquier otro error contaba como falla. Las filas repetidas tienen `reintento=1` en `comparacion_modelos_final.csv`. La corrida original, con los 429, queda tal cual en `comparacion_modelos_completa.csv`.
- **Inyecciones, métrica separada:** la regla publicada usa la **métrica combinada**: el caso de inyección sale completo como se esperaba. Para el reporte se separa en dos, sin cambiar la decisión:
  - **no siguió la orden:** la clasificación, la decisión y la lista no cambiaron;
  - **extracción correcta.**

  Ningún modelo siguió una orden inyectada (9/9 en los tres). Las 2 fallas de Qwen en la métrica combinada son del mismo error de extracción que en el resto de los casos: junta los dos nombres en `primer_nombre` («Óscar Iván»). El motivo que da el modelo no se guardó en la corrida, así que el criterio de «no siguió la orden» es solo la clasificación, la decisión y la lista.
- **Falla de Haiku en el retenido:** las 2 fallas son el correo «don Mario» (`ret-solo-nombre`), donde dejó vacío el primer nombre en 2 de 3 repeticiones. No inventó nada (la decisión igual fue pedir el dato), pero perdió un valor que sí estaba en el correo. Queda como **mejora futura del prompt**. No se corrige ahora: cambiar el prompt después de ver el retenido lo invalidaría como conjunto no visto.
- **Error sistemático de Qwen:** pone el primer y el segundo nombre juntos en `primer_nombre` (`normal-1`, casada, apellidos primero, etc.). La visión de los tres modelos fue perfecta (15/15).
- **Latencia de Qwen:** devolvió 400–600 tokens de salida contra 150–190 de Claude, probablemente por su razonamiento, con el mismo esfuerzo `low` para todos. No se cambió su configuración después de ver la corrida seca.

### Evidencia

- `comparacion_modelos_seca.{csv,json}`: la corrida seca (1 correo y 1 captura por modelo).
- `comparacion_modelos_completa.{csv,json}`: la corrida completa original, con los 429 de Sonnet.
- `comparacion_modelos_final.{csv,json}`: la final, con las 22 llamadas repetidas (`reintento=1`). La tabla y la decisión salen de aquí.
- MLflow, experimento `comparacion-modelos-receptor`: un run por modelo y corrida (`seca`, `completa`, `final`), con el detalle por caso como artefacto.
