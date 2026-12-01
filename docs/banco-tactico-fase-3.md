# Banco táctico de la fase 3

Protocolo de la [issue #19](https://github.com/IvanToribio/SaboAI/issues/19). La [#20](https://github.com/IvanToribio/SaboAI/issues/20) lo usará para comparar vistas y prompts y evaluar a un solo minero LLM en partidas sin conversación.

## Posiciones y aciertos

`tactical-bank-v1` contiene 28 posiciones reservadas. Cada una parte de un tablero distinto. Las posiciones de los pilotos anteriores quedan disponibles para ajustar el prompt y hacer diagnósticos. La comprobación de solapamiento incluyó `experiments/compare_models.py` de la rama de desarrollo. Los giros de un mismo tablero y los cambios de orden de sus opciones mantienen el mismo caso de origen.

| Familia | Casos | Criterio fijado antes de consultar al modelo |
| --- | ---: | --- |
| Victoria inmediata | 12 | El Motor confirma que la jugada termina la partida al conectar con el oro. El minero conoce el destino por mapa en seis posiciones y lo deduce tras ver dos piedras en las otras seis. |
| Avance útil | 8 | El túnel colocado queda conectado a la entrada y tiene una salida alcanzable hacia una casilla libre. Una colocación que solo cierra un extremo falla. Ninguna acción gana de inmediato. |
| Exploración con mapa | 8 | En cuatro posiciones, usar el mapa en cualquiera de los dos destinos aún desconocidos. En cuatro, usar la información disponible para colocar un túnel con una salida libre más cerca del oro que la salida libre más cercana antes de jugar. La distancia cuenta pasos ortogonales. En esos cuatro tableros, si el oro estuviera en otro destino, habría una jugada útil distinta y las respuestas del caso real fallarían. |

Todas las opciones legales que cumplen el criterio son válidas. Las opciones con distinta carta o giro se conservan como entradas distintas aunque produzcan el mismo movimiento físico. Para cada posición, usa `TacticalCase.observation()` como entrada de la vista. Esa observación contiene la información del minero activo y la lista legal. El estado privado y las respuestas viven en el evaluador. Mantén el mismo menú de acciones entre variantes y congela la configuración antes de ejecutar la comparación.

## Puntuación

- Una decisión final por posición. Aplica el protocolo de reintentos de la [#23](https://github.com/IvanToribio/SaboAI/issues/23). Una acción elegida por el modelo se puntúa por su resultado. Si se agotan los intentos y el sistema descarta automáticamente, registra un fallo táctico. Un fallo del servicio deja el caso pendiente hasta que pueda repetirse.
- Guarda por separado la latencia, los reintentos, los descartes automáticos y los fallos técnicos. Publica el número de casos completados, los aciertos y la referencia aleatoria por familia.
- La referencia de cada posición es el número de opciones que cuentan como acierto dividido por el total de opciones legales. Promedia primero dentro de cada familia y después entre las tres familias. Aplica la misma ponderación al resultado del modelo.
- El criterio de éxito exige al menos **10 de 12** victorias inmediatas y una media global **estrictamente mayor** que la del azar. El resultado global solo se decide al completar los 28 casos. En esta versión, el umbral de victoria inmediata ya implica superar la media aleatoria global, así que los resultados por familia siguen siendo necesarios para interpretar el rendimiento en avance y mapa.

`score_bank(cases, decisions)` recibe un diccionario de identificadores de posición a jugadas del Motor. Usa `None` para el descarte automático y omite las posiciones pendientes. La función devuelve los recuentos, la referencia exacta y el resultado del criterio de éxito.

## Compañeros durante las partidas

Solo el minero evaluado usa un LLM. Los otros cuatro aplican `fixed_miner_action(state, rng)`, con la misma política, sin conversación y usando las inspecciones del minero activo. Prioridades:

1. Conectar con el oro en ese turno cuando conoce o puede deducir dónde está y la victoria es segura con esa información.
2. Colocar un túnel conectado a la entrada que mantenga una salida alcanzable hacia una casilla libre.
3. Elegir entre todas las acciones legales.

En cada prioridad se elige uniformemente entre las opciones empatadas. Inicializa un generador `random.Random` para los bots con una semilla registrada por partida y reutilízalo en sus turnos. Registra por separado la semilla del reparto. La #20 integrará esta política en las partidas y recogerá sus resultados.

## Comprobación reproducible

```sh
PYTHONPATH=src python3 -m saboteurai.tactical_bank
PYTHONPATH=src python3 -m unittest discover -s tests -p test_tactical_bank.py
```

La primera orden construye el banco con el Motor y muestra la versión, la huella SHA-256 de los estados, opciones y respuestas, y las tasas del selector aleatorio. La segunda comprueba el banco, la puntuación y la política fija. Ambas se ejecutan sin consultas a modelos. La referencia de esta versión es **8,35 %** en victoria inmediata, **54,29 %** en avance útil, **7,68 %** en mapa y **23,44 %** global. La huella es `7ede9c0982582d42c4585c84a5e020926a823fba1329dfe282f907d818d8058d`.

Pasaron las 33 pruebas de `PYTHONPATH=src python3 -m unittest discover -s tests` y la comprobación de tipos con mypy en los dos archivos Python nuevos. Dos ejecuciones de prueba con cinco bots, semilla de reparto 19 y semilla de política 2319, produjeron las mismas 47 acciones legales y terminaron por agotamiento de cartas.

El siguiente paso es validar el protocolo de reintentos y descartes en la #23. Después, la #20 usará el banco reservado y la política fija en la evaluación del minero LLM.
