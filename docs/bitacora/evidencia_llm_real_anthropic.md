# Bitácora del caso `evidencia-llm`

Modo: **demo** · Operador: **equipo** · Versión: `` · Horas en America/Guatemala.

## 25/11/2026 16:32:08 · tramo «inicio»



| Paso | Tipo | ms | Estado | Salida (resumen) | Fuentes |
|---|---|---|---|---|---|
| RunnableSequence | CHAIN | 1099.7 | OK | {"raw": {"content": "{\"lista\": \"Lista Gris\"}", "additional_kwargs": {}, "response_met… |  |
| RunnableParallel<raw> | CHAIN | 1088.8 | OK | {"raw": {"content": "{\"lista\": \"Lista Gris\"}", "additional_kwargs": {}, "response_met… |  |
| ChatAnthropic | CHAT_MODEL | 1087.3 | OK | {"choices": [{"message": {"role": "assistant", "content": "{\"lista\": \"Lista Gris\"}", … |  |
| RunnableWithFallbacks | CHAIN | 9.7 | OK | {"raw": {"content": "{\"lista\": \"Lista Gris\"}", "additional_kwargs": {}, "response_met… |  |
| RunnableAssign<parsed,parsing_error> | CHAIN | 8.8 | OK | {"raw": {"content": "{\"lista\": \"Lista Gris\"}", "additional_kwargs": {}, "response_met… |  |
| RunnableParallel<parsed,parsing_error> | CHAIN | 7.6 | OK | {"parsed": {"lista": "Lista Gris"}, "parsing_error": null} |  |
| RunnableSequence | CHAIN | 5.8 | OK | {"lista": "Lista Gris"} |  |
| RunnableLambda | CHAIN | 1.4 | OK | {"content": "{\"lista\": \"Lista Gris\"}", "additional_kwargs": {}, "response_metadata": … |  |
| RunnableLambda | CHAIN | 2.6 | OK |  |  |
| PydanticOutputParser | CHAIN | 1.5 | OK | {"lista": "Lista Gris"} |  |

**Uso de tokens (MLflow):** entrada 261, salida 16 · **Costo estimado:** 0.000034 USD (anthropic, claude-haiku-5-5, precios de configs/precios.yaml)

Salida estructurada: `lista='Lista Gris'`
