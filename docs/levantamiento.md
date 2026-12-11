# Levantamiento con la analista: dónde quedó cada hoja

El levantamiento se hizo con un libro de Excel que la analista (dueña de la tarea) llenó en dos rondas: la primera en noviembre y la segunda, la hoja 10, respondida el 1 de diciembre de 2026.

**El Excel original no se publica.** Contiene respuestas internas del área y ejemplos que podrían tener datos de personas reales. Este índice dice qué tenía cada hoja y dónde quedó en el repositorio, **sin copiar ningún valor**. Los nombres, NIT y cuentas del repositorio son sintéticos ([D23](../DECISIONES.md)).

## Cómo se cita una hoja en el código

`configs/reglas.yaml` y los comentarios del código citan la fuente de cada regla:

- `h3 r9` = regla 9 de la hoja 3.
- `h4 #N` = punto N de la hoja 4.
- `h10 #N` = pregunta N de la hoja 10 (segunda ronda).

Cada regla también declara su origen: `analista` o `supuesto_equipo` ([D27](../DECISIONES.md)).

## Índice

| Hoja | Qué tenía | Dónde quedó |
|---|---|---|
| Instrucciones | Cómo llenar el libro | — |
| 1 · Lista de morosidad | Columnas de la Lista Gris y formatos del NIT | [`configs/fuentes.yaml`](../configs/fuentes.yaml) (`lista`) · [`src/validacion/nit.py`](../src/validacion/nit.py) ([D12](../DECISIONES.md)) · [`src/validacion/generador.py`](../src/validacion/generador.py) |
| 2 · Gestionadora | Columnas de los archivos de pagos y sus estatus | [`configs/fuentes.yaml`](../configs/fuentes.yaml) (`gestionadora`) · [`src/validacion/generador.py`](../src/validacion/generador.py) |
| 3 · Reglas | Orden de búsqueda y reglas de clasificación (T1–T6, E, X) | [`configs/reglas.yaml`](../configs/reglas.yaml) (citas `h3 rN`) · [`src/validacion/reglas.py`](../src/validacion/reglas.py) · [`src/validacion/investigador.py`](../src/validacion/investigador.py) · [`src/validacion/receptor.py`](../src/validacion/receptor.py) |
| 4 · Nombres | Cómo comparar nombres: apellidos invertidos, componentes faltantes, iniciales y errores de digitación | [`src/validacion/nombres.py`](../src/validacion/nombres.py) · [`configs/reglas.yaml`](../configs/reglas.yaml) (citas `h4 #N`) · [`tests/test_nombres.py`](../tests/test_nombres.py) |
| 5 · Plantillas | Textos de respuesta de la analista por tipo de caso | [`configs/plantillas.yaml`](../configs/plantillas.yaml) · [`src/validacion/redactor.py`](../src/validacion/redactor.py) ([D28](../DECISIONES.md)) |
| 6 · Casos ambiguos | Casos dudosos y cómo los resuelve | Reglas de escalamiento (E) en [`configs/reglas.yaml`](../configs/reglas.yaml) · casos de evaluación que citan `h6` en [`evaluacion/casos.json`](../evaluacion/casos.json) |
| 7 · Otras listas | Lista Negra y Lista de referencia: a quién se trasladan | Traslado (X) en [`configs/plantillas.yaml`](../configs/plantillas.yaml) (`AREA_TRASLADO`) · [`configs/prompts/`](../configs/prompts/) (`otra_lista`) · casos `EV-X-*` |
| 8 · Preguntas del equipo | Primera ronda: formato de las fuentes (columnas del nombre, solo NIT, una fila por cuenta) | [`configs/fuentes.yaml`](../configs/fuentes.yaml) · [`src/validacion/generador.py`](../src/validacion/generador.py) |
| 9 · Registro de línea base | Tiempo por caso de la operación diaria (23 al 27 de noviembre) | [`evaluacion/linea_base/registro_analista.csv`](../evaluacion/linea_base/registro_analista.csv): solo fecha, tipo, minutos, uso de la SAT, uso de los archivos de pagos y origen |
| 10 · Preguntas, ronda 2 | Reglas que faltaban: estatus FRAUDE, finiquitos, pedido de datos, comentarios de la lista | [`configs/reglas.yaml`](../configs/reglas.yaml) (citas `h10 #N`) · [`src/validacion/esquemas.py`](../src/validacion/esquemas.py) · supuestos del equipo A–F donde no hubo respuesta ([D27](../DECISIONES.md)) |
| Catálogos | Listas desplegables del libro (tipos de caso, sí/no, origen, entre otras) | Códigos de tipo de [`evaluacion/linea_base/`](../evaluacion/linea_base/LEEME.md) y taxonomía T1–T6, E, X, P |

## Qué se usó para la evaluación

Los esperados de los 51 casos de [`evaluacion/casos.json`](../evaluacion/casos.json) se escribieron a mano desde estas hojas y desde los supuestos del equipo. El campo `regla` de cada caso cita su fuente: 48 se versionaron antes del Dictaminador y 3 (supuestos C y F) después, desde la definición del supuesto, no desde el código ([`docs/evaluacion/evaluacion_reglas.md`](evaluacion/evaluacion_reglas.md)).
