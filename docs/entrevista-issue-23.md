# Entrevista de la issue #23

[Issue #23](https://github.com/IvanToribio/SaboAI/issues/23) · [Diagnóstico del piloto largo](diagnostico-partidas.md)

Iván confirmó las decisiones y la comparación se ejecutó el 1 de diciembre de 2026.

## Comparación

- Usar Llama 3.1 8B en local. Comparar salida libre y salida restringida mediante el campo `format` de Ollama, con un entero entre `1` y el número de acciones legales. Mantener el mismo modelo, prompt, contexto, orden de opciones, parámetros de generación (incluido el límite de salida), timeout y validador del controlador. Aplicar la variante asignada tanto a la elección inicial como a su corrección.
- Usar el caso preparado del diagnóstico para intentar reproducir el fallo conocido. Evaluar aparte seis posiciones tácticas con tres órdenes fijados de antemano por posición, lo que da 18 pares. Si la variante libre da cero respuestas inválidas en esas posiciones, el resultado queda inconcluso para la reducción de errores.
- Mantener la política del controlador. Una jugada inválida da lugar a una corrección. Si la corrección también es inválida, el controlador aplica un [descarte automático](../GLOSSARY.md). Un fallo técnico permite repetir la misma consulta una vez. Si el proveedor vuelve a fallar, se interrumpe la partida. Un descarte elegido por el modelo se registra como su jugada.

## Registro

- Anotar por turno si la primera respuesta recibida para elegir la acción fue válida, inválida o no llegó por fallo técnico. Contar por separado correcciones de jugada, reintentos técnicos, timeouts, otros fallos técnicos y descartes automáticos.
- Medir el acierto táctico de la jugada finalmente elegida por el modelo sobre el total de turnos probados y sobre los turnos con una elección válida del modelo.
- Aplicar Pydantic estricto después a las respuestas guardadas y contar cuáles cambiarían de clasificación respecto al validador del controlador. Usar esta revisión para medir diferencias de validación. Valorar sus efectos sobre las correcciones requeriría una prueba posterior en el controlador.
- Publicar en la issue la configuración, los resultados y el siguiente paso cuando se ejecute la comparación.

## Verificación con respuestas simuladas

Las pruebas existentes cubren los dos casos acordados. [El test del adaptador de Ollama](../tests/test_ollama_model.py) simula dos timeouts durante la elección y verifica que se registra una interrupción por fallo técnico sin aplicar un descarte. [El test del controlador](../tests/test_controller.py) fuerza dos elecciones inválidas y verifica que el controlador descarta la primera carta de la mano.

## Resultado del piloto

Se usó Ollama 0.40.11 con `llama3.1:8b` local (ID `46e0c10c039e`). En ambas variantes se fijaron la temperatura a 0, la semilla de generación a 42, el contexto a 65.536 tokens, el límite de salida a 96 tokens y el timeout por operación a 120 s. Se alternó qué variante iba primero y se verificó que las consultas iniciales coincidieran en los 19 pares.

En el caso preparado del diagnóstico, la salida libre necesitó una corrección y la restringida fue válida a la primera. Ninguna eligió la jugada ganadora.

| Banco táctico | Libre | Restringida |
| --- | ---: | ---: |
| Primera respuesta válida | 6/18 | 18/18 |
| Primera respuesta inválida | 12/18 | 0/18 |
| Correcciones de jugada | 12 | 0 |
| Descartes automáticos | 2 | 0 |
| Aciertos sobre todos los turnos | 5/18 | 6/18 |
| Aciertos sobre elecciones válidas del modelo | 5/16 | 6/18 |
| Timeouts | 0 | 0 |
| Reintentos técnicos | 0 | 0 |
| Otros fallos técnicos | 0 | 0 |
| Respuestas que cambian de clasificación con Pydantic estricto | 7/30 | 0/18 |

El esquema eliminó las respuestas iniciales inválidas y los descartes automáticos en este piloto. La diferencia de acierto corresponde a una pareja de decisiones. Pydantic estricto habría rechazado siete respuestas libres que aceptó el controlador, incluidas respuestas con una línea `Respuesta: 1`. El piloto midió el formato en turnos aislados.

El siguiente paso es conservar el esquema y el validador actual en la próxima prueba corta en partida. La [prueba en partida corta](prototipo-partida-23.md) ya se completó y confirma la decisión para el siguiente piloto. La evaluación en partidas completas queda en la [#20](https://github.com/IvanToribio/SaboAI/issues/20).

Para reproducir el piloto y guardar las consultas, respuestas y validaciones completas, ejecutar desde la raíz con Ollama local disponible.

```sh
PYTHONPATH=src python3 experiments/compare_action_schema.py > /tmp/saboai-issue-23-results.jsonl
```
