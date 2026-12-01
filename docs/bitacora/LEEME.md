# Evidencia de la bitácora

Extractos generados con `scripts/extracto_bitacora.py <caso_id>` (modo resumido) desde MLflow.

| Archivo | Qué muestra | Cómo se generó |
|---|---|---|
| `evidencia_llm_real_anthropic.md` | Una llamada real a Claude Haiku 5.5 anidada en la traza, con tokens y costo | Script de prueba, sin interfaz |
| `comparacion_openrouter_anthropic.md` | El mismo caso con captura por OpenRouter y por Anthropic: resultado, tokens, costo y modelo | Script de comparación, una corrida autorizada por proveedor |
| `caso_demo_t4_claude.md` | Un caso T4 → verificación → T5 recorrido por la interfaz, con el Receptor real (Claude) y agentes de demostración | `AppTest` contra el MLflow del compose |

**Importante para el documento final:** estos casos corren por `AppTest`, así que `segundos_pantalla` es 0 en todos los tramos. La evidencia de la sección 4 y la medición de impacto deben salir de una **corrida humana real** (la analista o un integrante usando la interfaz, con tiempos de pantalla reales y su cronómetro de punta a punta en la hoja 9), con casos sintéticos y operador explícito.
