<!-- Evidencia del arreglo de las pausas (D19): caso real con Claude Haiku 5.5 por Anthropic, agentes de demostración, correo y captura sintéticos de datos/ejemplos. MLflow temporal; extracto generado con scripts/extracto_bitacora.py. En el extracto completo del mismo caso hay 0 spans en ERROR. -->

# Bitácora del caso `EVID-PAUSA`

Modo: **demo** · Operador: **equipo** · Versión: `local` · Horas en America/Guatemala · Extracto resumido (sin pasos internos de LangChain).

## 30/11/2026 20:32:26 · tramo «inicio»

decision_entrada=valida · segundos_pantalla=20.0 · latencia_seg=3.782 · estado=abierto

| Paso | Tipo | ms | Estado | Tokens (entrada / salida) | Salida (resumen) | Fuentes |
|---|---|---|---|---|---|---|
| receptor | AGENT | 3756.8 | OK |  | {"entrada": {"decision": "valida", "datos": {"primer_nombre": {"valor": "Andrea", "fuente… |  |
| ChatAnthropic | CHAT_MODEL | 1863.3 | OK | 1173 / 122 | {"choices": [{"message": {"role": "assistant", "content": "{\"legible\": true, \"transcri… |  |
| ChatAnthropic | CHAT_MODEL | 1872.8 | OK | 2088 / 166 | {"choices": [{"message": {"role": "assistant", "content": "{\"clasificacion\":\"lista_gri… |  |
| verificar_extraccion | PARSER | 1.2 | OK |  | [{"primer_nombre": {"valor": "Andrea", "fuente": {"origen": "correo", "archivo": null, "h… |  |
| confirmar_entrada | CHAIN | 0.9 | PAUSA |  | {"pausa": [{"tipo": "confirmar_entrada", "caso_id": "EVID-PAUSA", "correo": "Buen día, po… |  |

## 30/11/2026 20:32:30 · tramo «confirmacion»

decision_entrada=valida · tipo=T2 · segundos_pantalla=15.0 · latencia_seg=0.040 · estado=abierto

| Paso | Tipo | ms | Estado | Tokens (entrada / salida) | Salida (resumen) | Fuentes |
|---|---|---|---|---|---|---|
| confirmar_entrada | CHAIN | 0.5 | OK |  | {"entrada": {"decision": "valida", "datos": {"primer_nombre": {"valor": "Andrea", "fuente… |  |
| investigador | AGENT | 0.8 | OK |  | {"evidencia": {"registros_lista": [{"valores": {"nombre": "ANDREA SOFIA MORALES PAIZ", "n… |  |
| buscar_por_nit | RETRIEVER | 0.2 | OK |  | [{"valores": {"nombre": "ANDREA SOFIA MORALES PAIZ", "nit": "5832107-1", "cuenta": "00051… | demo_lista_gris.xlsx:2 |
| buscar_por_cuenta | RETRIEVER | 0.1 | OK |  | [{"valores": {"nit": "5832107-1", "cuenta": "00051823470091234", "estatus": "PAGADO", "fe… | demo_gestionadora.xlsx:2 |
| dictaminador | AGENT | 0.3 | OK |  | {"dictamenes": [{"tipo": "T2", "reglas_aplicadas": ["DEMO-pagado"], "justificacion": "Pag… |  |
| redactor | AGENT | 0.7 | OK |  | {"borradores": [{"clase": "correo", "destinatario": "ejecutivo", "plantilla_id": "demo-T2… |  |
| redactar_con_respaldo | CHAIN | 0.3 | OK |  | {"cuerpo": "Buen día. Se validó y el cliente ANDREA SOFIA MORALES PAIZ, NIT 5832107-1, ya… |  |
| verificar_borrador | TOOL | 0.1 | OK |  | {"ok": true, "no_encontrados": []} |  |
| revision | CHAIN | 0.5 | PAUSA |  | {"pausa": [{"tipo": "revision", "caso_id": "EVID-PAUSA", "entrada": {"decision": "valida"… |  |

## 30/11/2026 20:32:30 · tramo «revision»

decision_entrada=valida · tipo=T2 · decision_revision=aprobado · segundos_pantalla=25.0 · latencia_seg=0.007 · estado=terminado

| Paso | Tipo | ms | Estado | Tokens (entrada / salida) | Salida (resumen) | Fuentes |
|---|---|---|---|---|---|---|
| revision | CHAIN | 0.3 | OK |  | {"revisiones": [{"decision": "aprobado", "tipo_corregido": null, "textos_finales": {}, "e… |  |
