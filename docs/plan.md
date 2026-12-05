# Plan de Echo

Echo pasa de "una cara que charla" a un asistente completo: recuerda, hace cosas y se le puede ampliar. Se toma como base lo que funcionó en el asistente de K-Desktop (retirado en la 5.1.1), adaptado a Python y a un avatar que habla.

Cada fase se termina entera antes de empezar la siguiente:

- funciona con voz y por escrito;
- tiene su página en Ajustes con el estilo de Echo;
- queda en el registro;
- se prueba de verdad;
- se documenta.

## Fase 1 · Memoria y conversación · hecha

**Significado (embeddings)**

- Se usa EmbeddingGemma-300m (ONNX cuantizado, en CPU), el mismo que usaba K-Desktop.
- Sirve para tres cosas: encontrar los recuerdos que vienen a cuento, elegir herramientas y buscar en documentos.
- Se descarga una vez a `models/embeddinggemma/`. Los vectores se guardan en caché.

**Memoria**: lo que sabe de ti, en `data/memory.json`.

- *Al responder*: le llegan los recuerdos que tienen que ver con lo que dices (por palabras y por significado) y los más importantes. Como mucho, unos pocos.
- *Después de cada intercambio*: el mismo modelo lee lo que has dicho y apunta lo que vale la pena recordar durante meses. Solo apunta lo que dices tú de ti, nunca lo que dice ella, y comprueba que salga de tus palabras.
- *Frases fijas*:
  - "recuerda que…" lo reescribe como datos cortos;
  - "olvida que…" lo borra;
  - "¿qué sabes de mí?" lo cuenta.
- *Ajustes › Memoria*:
  - la lista, con un buscador;
  - editar, borrar o añadir recuerdos;
  - el interruptor "Aprender sola de las conversaciones";
  - el botón "Olvidarlo todo".

**Conversación**

- Se guarda en `data/conversation.json` y sobrevive a reinicios.
- Tras unas horas sin hablar empieza un tema nuevo, aunque los recuerdos se quedan.
- La fecha y la hora van siempre en sus instrucciones.

**Registro de actividad**

- Va en `data/activity.jsonl`: qué ha hecho, cómo (frase fija, IA o herramienta) y si salió bien.

## Fase 2 · Herramientas · hecha

Diseño y estado en [herramientas.md](herramientas.md).

**El marco**

- Las herramientas se le pasan al modelo como funciones (tool calling compatible con OpenAI; Bonsai lo soporta con `--jinja`).
- En cada orden solo le llegan las pocas que vienen a cuento: las elige el significado de sus frases de ejemplo (como mucho 5), más las usadas en el intercambio anterior.
- Mientras una herramienta trabaja, lo dice ("un momento…") y la cara lo muestra.

**Riesgo**

- Cada herramienta es *sin preguntar*, *la primera vez* o *siempre*.
- Pregunta por voz y en pantalla. Se contesta "sí", "no" o "sí, y no vuelvas a preguntar".

**Deshacer**: lo que se puede deshacer tiene su "deshaz eso".

**Incluidas**

| Tema | Herramientas |
|---|---|
| Hora y avisos | hora y fecha, temporizadores y recordatorios (sobreviven a reinicios), cuentas con fechas, calculadora |
| Tiempo y conversiones | el tiempo (Open-Meteo), unidades, monedas (BCE) |
| Internet | buscar, leer una página, abrir una web |
| PC | abrir programas, volumen, qué suena y controlarlo, estado del PC (CPU, GPU, memoria), bloquear, captura |
| Archivos | buscar (índice de Windows), abrir, leer |
| Pantalla y textos | leer la pantalla (OCR de Windows), portapapeles, traducir o corregir lo seleccionado |
| Notas | apuntar, buscar, cambiar, borrar |
| Memoria | recordar y olvidar (como herramientas también) |

**Ajustes › Herramientas**

- Todas las herramientas, por temas, con un buscador.
- Cada una con su interruptor, "cuándo pregunta" y un botón *Probar* con formulario.

**Ajustes › Actividad**: el registro, con *Deshacer*.

## Fase 3 · Herramientas propias y servidores MCP

- ~~K-Desktop~~ (hecho, por su API web en vez de MCP): Echo se empareja como un dispositivo y cada comando y cada evento de K-Desktop es una herramienta suya. Ajustes › Conexiones. El token va en el almacén de secretos (`vault.py`, DPAPI).
- Si algún día hace falta más (leer el estado de K-Desktop, sus ajustes), un servidor MCP hecho en el workspace de K-Desktop: para Echo sería un MCP más.

- **Herramientas JSON** sin programar, en `data/tools/`:
  - de tipo `http`, `script` (ps1, bat, py, js) y `routine`;
  - con parámetros, ejemplos, `say` y riesgo;
  - con su esquema, para que el editor avise de los errores.
- ~~**Secretos**~~ (hecho: `vault.py`, DPAPI; el token de K-Desktop es el primero). Falta su página en Ajustes cuando haya herramientas propias que los usen.
- **Servidores MCP**:
  - por comando o por dirección;
  - con importación desde la configuración de Claude Desktop o mcpo;
  - se arrancan solo cuando hace falta y se paran tras un rato sin uso.
- Ajustes › Herramientas › Propias, Secretos y Servidores MCP.

## Fase 4 · Conversación avanzada

**Respuestas largas**

- Urgente desde el 6-dic: el código ya no se lee en voz alta (los bloques ``` se saltan), pero tampoco se ve. La hoja lo resolvería.
- Si pides algo extenso (una explicación, una lista, un texto), dice un resumen y enseña el texto entero en una hoja de lectura en la pantalla, con su estilo.
- Desde la hoja: copiar, guardar como nota o que te la lea entera.
- Los cuentos se leen enteros, como ahora.

**Más frases fijas**: "repite", "deshaz eso", "piénsalo bien" (usa el modo de pensar del modelo) y "está mal".

**Documentos ("Lo que sabe")**

- Carpetas tuyas indexadas por significado: busca en ellas y cita lo que encuentra.

## Fase 5 · Voz y presencia

- **Detector propio de la palabra de activación**, como el de K-Desktop:
  - grabas tu voz unas veces y se entrena (embeddings de openWakeWord, DTW y regresión);
  - después Parakeet confirma.
  - Es más rápido y fiable que esperar a la transcripción.
- **Bajar el volumen de lo demás** mientras te escucha y mientras habla. Se restaura siempre, aunque algo falle.
- ~~**Servidor web en el propio programa**~~ (hecho): la pantalla y los ajustes en el navegador, en este PC o en la red con clave. La voz suena en una sola pantalla.
- **App de Android**: hablarle con el micro del móvil y que suene en el móvil, como la app de K-Desktop.
  - Ya preparado en el núcleo: entra por la red con la clave (`?key=` en la dirección del WebSocket), se anuncia como pantalla (`screen`) y puede quedarse con la voz (`take_voice`).
  - Falta: mandar el audio del micro al núcleo (otra fuente para listen.py, sin la cancelación de eco de Windows) y la app en sí.

## Fase 6 · Avatares

- Varios avatares, cada uno con nombre, historia, personalidad, voz, cara y colores.
- Crear, duplicar, cambiar y exportar.

## Pendiente, transversal

- Turnos con herramientas más rápidos: hoy son 3,5–5 s hasta la respuesta, y «un momento…» suena antes.
- **Parakeet** entiende mal al usuario, sobre todo con erre y con nombres («Cron» por Chrome, «Ain» por AIMP, «damas» por ramas). Plan propuesto:
  1. medir con su voz: guardar el audio de cada frase con lo entendido y corregir 50–100 en Ajustes (necesita su permiso para grabar);
  2. corregir nombres conocidos por cómo suenan (su nombre, programas, comandos de K-Desktop, reproductores);
  3. según la medida: Whisper large-v3-turbo (admite una lista de palabras esperadas) o Canary, solo o detrás de Parakeet cuando dude; o afinar Parakeet con su voz.
- ~~Cortes en su forma de hablar~~ (hecho el 5-dic: se recorta el silencio de Libra y la pausa sale de la puntuación). Falta su opinión.
- El modelo a veces escribe en vez de llamar a la herramienta aunque se le obligue: se reintenta y se guarda en `data/tool_text.jsonl`. Mirar ese archivo para ver por qué.
