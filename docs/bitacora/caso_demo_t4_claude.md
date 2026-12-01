# Bitácora del caso `C-20261125-902`

Modo: **demo** · Operador: **equipo** · Versión: `6e86515` · Horas en America/Guatemala · Extracto resumido (sin pasos internos de LangChain).

## 25/11/2026 16:57:56 · tramo «inicio»

decision_entrada=valida · segundos_pantalla=0.0 · latencia_seg=1.746 · estado=abierto

| Paso | Tipo | ms | Estado | Tokens (entrada / salida) | Salida (resumen) | Fuentes |
|---|---|---|---|---|---|---|
| receptor | AGENT | 1735.3 | OK |  | {"entrada": {"decision": "valida", "datos": {"primer_nombre": {"valor": "Claudia", "fuent… |  |
| ChatAnthropic | CHAT_MODEL | 1723.7 | OK | 1993 / 177 | {"choices": [{"message": {"role": "assistant", "content": "{\"clasificacion\":\"lista_gri… |  |
| verificar_extraccion | PARSER | 0.6 | OK |  | [{"primer_nombre": {"valor": "Claudia", "fuente": {"origen": "correo", "archivo": null, "… |  |
| confirmar_entrada | CHAIN | 0.4 | PAUSA |  | {"pausa": [{"tipo": "confirmar_entrada", "caso_id": "C-20261125-902", "correo": "Buen día… |  |

## 25/11/2026 16:57:57 · tramo «confirmacion»

decision_entrada=valida · tipo=T4 · segundos_pantalla=0.0 · latencia_seg=0.019 · estado=abierto

| Paso | Tipo | ms | Estado | Tokens (entrada / salida) | Salida (resumen) | Fuentes |
|---|---|---|---|---|---|---|
| confirmar_entrada | CHAIN | 0.3 | OK |  | {"entrada": {"decision": "valida", "datos": {"primer_nombre": {"valor": "Claudia", "fuent… |  |
| investigador | AGENT | 0.5 | OK |  | {"evidencia": {"registros_lista": [{"valores": {"nombre": "CLAUDIA REGINA SOTO YAX", "nit… |  |
| buscar_por_nit | RETRIEVER | 0.2 | OK |  | [{"valores": {"nombre": "CLAUDIA REGINA SOTO YAX", "nit": "7023418-3", "cuenta": "0007035… | demo_lista_gris.xlsx:4 |
| buscar_por_cuenta | RETRIEVER | 0.1 | OK |  | [] |  |
| dictaminador | AGENT | 0.2 | OK |  | {"dictamenes": [{"tipo": "T4", "reglas_aplicadas": ["DEMO-finiquito"], "justificacion": "… |  |
| redactor | AGENT | 0.5 | OK |  | {"borradores": [{"clase": "correo", "destinatario": "area_verificacion", "plantilla_id": … |  |
| redactar_con_respaldo | CHAIN | 0.3 | OK |  | {"cuerpo": "Buen día. Solicito verificar la validez del finiquito del cliente CLAUDIA REG… |  |
| verificar_borrador | TOOL | 0.1 | OK |  | {"ok": true, "no_encontrados": []} |  |
| revision | CHAIN | 0.3 | PAUSA |  | {"pausa": [{"tipo": "revision", "caso_id": "C-20261125-902", "entrada": {"decision": "val… |  |

## 25/11/2026 16:57:57 · tramo «revision»

decision_entrada=valida · tipo=T4 · decision_revision=aprobado · segundos_pantalla=0.0 · latencia_seg=0.009 · estado=abierto

| Paso | Tipo | ms | Estado | Tokens (entrada / salida) | Salida (resumen) | Fuentes |
|---|---|---|---|---|---|---|
| revision | CHAIN | 0.3 | OK |  | {"revisiones": [{"decision": "aprobado", "tipo_corregido": null, "textos_finales": {}, "e… |  |
| espera_verificacion | CHAIN | 0.2 | PAUSA |  | {"pausa": [{"tipo": "verificacion_finiquito", "caso_id": "C-20261125-902", "dictamen": {"… |  |

## 25/11/2026 16:57:57 · tramo «verificacion»

decision_entrada=valida · tipo=T5 · segundos_pantalla=0.0 · latencia_seg=0.019 · estado=abierto

| Paso | Tipo | ms | Estado | Tokens (entrada / salida) | Salida (resumen) | Fuentes |
|---|---|---|---|---|---|---|
| espera_verificacion | CHAIN | 0.3 | OK |  | {"verificacion_finiquito": "valido", "tiempos": [{"interrupcion": "verificacion", "segund… |  |
| dictaminador | AGENT | 0.3 | OK |  | {"dictamenes": [{"tipo": "T5", "reglas_aplicadas": ["DEMO-verificacion"], "justificacion"… |  |
| redactor | AGENT | 0.6 | OK |  | {"borradores": [{"clase": "correo", "destinatario": "ejecutivo", "plantilla_id": "demo-T5… |  |
| redactar_con_respaldo | CHAIN | 0.3 | OK |  | {"cuerpo": "Buen día. Se validó y el cliente CLAUDIA REGINA SOTO YAX, NIT 7023418-3, ya f… |  |
| verificar_borrador | TOOL | 0.1 | OK |  | {"ok": true, "no_encontrados": []} |  |
| revision | CHAIN | 0.4 | PAUSA |  | {"pausa": [{"tipo": "revision", "caso_id": "C-20261125-902", "entrada": {"decision": "val… |  |

## 25/11/2026 16:57:58 · tramo «revision»

decision_entrada=valida · tipo=T5 · decision_revision=aprobado · segundos_pantalla=0.0 · latencia_seg=0.012 · estado=terminado

| Paso | Tipo | ms | Estado | Tokens (entrada / salida) | Salida (resumen) | Fuentes |
|---|---|---|---|---|---|---|
| revision | CHAIN | 0.4 | OK |  | {"revisiones": [{"decision": "aprobado", "tipo_corregido": null, "textos_finales": {}, "e… |  |
