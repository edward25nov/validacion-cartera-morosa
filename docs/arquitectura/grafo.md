# Grafo de agentes

Generado desde el código con `python scripts/diagrama_grafo.py` (no editar a mano).

- Agentes: `receptor`, `investigador`, `dictaminador`, `redactor`.
- Intervenciones de la analista (interrupciones): `confirmar_entrada` (#0), `revision` (#1), `espera_verificacion` (#2).
- `reclasificacion`: aplica el tipo que corrige la analista en la revisión.

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	receptor(receptor)
	confirmar_entrada(confirmar_entrada)
	investigador(investigador)
	dictaminador(dictaminador)
	reclasificacion(reclasificacion)
	redactor(redactor)
	revision(revision)
	espera_verificacion(espera_verificacion)
	__end__([<p>__end__</p>]):::last
	__start__ --> receptor;
	confirmar_entrada -.-> investigador;
	confirmar_entrada -.-> redactor;
	confirmar_entrada -.-> revision;
	dictaminador -.-> redactor;
	dictaminador -.-> revision;
	espera_verificacion --> dictaminador;
	investigador --> dictaminador;
	receptor --> confirmar_entrada;
	reclasificacion -.-> redactor;
	reclasificacion -.-> revision;
	redactor --> revision;
	revision -.-> __end__;
	revision -.-> espera_verificacion;
	revision -.-> reclasificacion;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```
