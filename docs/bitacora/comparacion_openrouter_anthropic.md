# Corrida de prueba con OpenRouter (25/11/2026)

Un solo caso, autorizado por Edward, con `PROVEEDOR_LLM=openrouter` solo para ese proceso (el `.env` siguió en `anthropic`). Para comparar se corrió el mismo caso con Anthropic.

**Caso:** captura sintética `captura_lista_negra.png` + correo con un cliente de la lista de demostración; agentes de demostración, modo demo. Dos llamadas al modelo: la visión sobre la captura y la extracción del correo.

| | OpenRouter | Anthropic |
|---|---|---|
| Mensaje multimodal | Funcionó (ChatOpenAI → OpenRouter); no cayó a texto | Funcionó (ChatAnthropic) |
| Origen del mensaje de denegación | captura | captura |
| Resultado | trasladar · Lista Negra | trasladar · Lista Negra |
| Modelo que respondió | `anthropic/claude-haiku-5.5` | `claude-haiku-5-5` |
| Tokens visión (entrada / salida) | 1,180 / 124 | 1,173 / 290 (168 de razonamiento) |
| Tokens extracción (entrada / salida) | 2,031 / 183 | 2,036 / 178 |
| Tokens del caso en el run (entrada / salida) | 3,211 / 307 | 3,209 / 468 |
| Costo estimado del caso (precios de `configs/precios.yaml`) | 0.00047 USD | 0.00055 USD |

**Observaciones**

- El mismo caso da el mismo resultado por los dos proveedores, con prácticamente los mismos tokens de entrada.
- La diferencia en tokens de salida está en la llamada de visión: por Anthropic el modelo usó 168 tokens de razonamiento (esfuerzo `low`); por OpenRouter no se reportaron tokens de razonamiento.
- **Limitación:** la metadata que devuelve LangChain con OpenRouter trae el id del modelo (`anthropic/claude-haiku-5.5`), pero no el proveedor de inferencia que OpenRouter usó por debajo. La configuración pide Anthropic primero (`provider.order = ["anthropic"]`, con respaldo permitido), pero esta corrida no permite confirmar que no hubo respaldo a otro proveedor.
