# Salida restringida en una partida corta

[Issue #23](https://github.com/IvanToribio/SaboAI/issues/23) · [Comparación en el banco táctico](entrevista-issue-23.md)

El prototipo comprueba si el esquema de Ollama sigue reduciendo las respuestas inválidas cuando cada jugada modifica las observaciones siguientes. También registra hasta dónde llega el túnel conectado a la entrada y el resultado de la partida.

## Prueba

Dos partidas de hasta ocho turnos desde el mismo reparto (semilla 11). Llama 3.1 8B local elige las acciones de los cinco mineros. Las intervenciones se fijan en `SILENCIO` para aislar las decisiones de juego. Se mantiene el validador del controlador y solo se alterna la restricción de salida. Se ejecuta primero la partida libre.

La temperatura es 0, la semilla de generación es 42, el contexto es de 65.536 tokens, el límite de salida es de 96 tokens y el timeout es de 120 s. El avance se mide como la coordenada este más alta del túnel conectado a la entrada.

```sh
PYTHONPATH=src python3 experiments/prototype_short_action_schema.py "$(mktemp -d)"
```

## Resultado

| Métrica en ocho turnos | Salida libre | Salida restringida |
| --- | ---: | ---: |
| Respuestas válidas al primer intento | 0/8 | 8/8 |
| Correcciones de jugada | 8 | 0 |
| Descartes automáticos | 4 | 0 |
| Túneles colocados | 3 | 7 |
| Destinos inspeccionados | 0 | 1 |
| Extremo este conectado a la entrada | x = 0 | x = 1 |
| Tiempo en consultas de acción | 82,68 s | 29,36 s |
| Timeouts, reintentos técnicos y otros fallos técnicos | 0 | 0 |

Las dos partidas se detuvieron al alcanzar el límite de ocho turnos, con el oro aún sin conectar. Las primeras dos jugadas coincidieron. En el turno 3 la variante libre descartó automáticamente y la restringida colocó un túnel. La primera diferencia entre las observaciones llegó en el turno 4. Los dos registros se reprodujeron con el motor.

El esquema evitó las ocho correcciones y los cuatro descartes automáticos observados con la salida libre. La variante restringida colocó más túneles y avanzó una casilla al este en este reparto. Conservar el esquema y el validador del controlador. Para evaluar el efecto sobre las victorias hacen falta partidas completas con más repartos. El tiempo observado incluye la carga del modelo y el posible efecto de ejecutar la salida libre primero.
