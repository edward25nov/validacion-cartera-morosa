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
