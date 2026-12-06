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
| PC | abrir programas, volumen, qué suena y controlarlo, estado del PC (CPU, GPU, memoria), bloquear, captura (las dos últimas hechas el 6-dic) |
| Archivos | buscar (índice de Windows), abrir, leer (hecho el 6-dic, como `Files.cs` de K-Desktop) |
| Pantalla y textos | leer la pantalla (OCR de Windows), portapapeles, traducir o corregir lo seleccionado (hecho el 6-dic, como `Sight.cs`, `Clipboard.cs` y `Writing.cs`) |
| Notas | apuntar, buscar, cambiar, borrar |
| Memoria | recordar y olvidar (como herramientas también) |

**Ajustes › Herramientas**

- Todas las herramientas, por temas, con un buscador.
- Cada una con su interruptor, "cuándo pregunta" y un botón *Probar* con formulario.

**Ajustes › Actividad**: el registro, con *Deshacer*.

## Fase 3 · Herramientas propias y servidores MCP

- ~~K-Desktop~~ (hecho, por su API web en vez de MCP): Echo se empareja como un dispositivo y cada comando y cada evento de K-Desktop es una herramienta suya. Ajustes › Conexiones. El token va en el almacén de secretos (`vault.py`, DPAPI).
- Si algún día hace falta más (leer el estado de K-Desktop, sus ajustes), un servidor MCP hecho en el workspace de K-Desktop: para Echo sería un MCP más.

- ~~**Herramientas JSON**~~ (hecho el 6-dic, `tools/custom.py`): un archivo por herramienta en `data/tools/`, con el formato del asistente de K-Desktop (sus archivos valen tal cual): `http`, `script` (ps1, bat, cmd, py, js, exe), `kdesktop` (un comando por su nombre) y `routine` (pasos: otra herramienta, un comando, una espera). Con parámetros, ejemplos, `say`, riesgo y `{{secret:nombre}}`. Se leen solas al guardar; el esquema (`tool.schema.json`) se copia a la carpeta para que el editor avise de los errores, y Ajustes los explica en palabras.
- ~~**Secretos**~~ (hecho: `vault.py`, DPAPI). Su página está en Ajustes › Herramientas: nombres, nunca valores.
- ~~**Servidores MCP**~~ (hecho el 6-dic, `tools/mcp.py`, sin SDK): por comando (stdio) o por dirección (HTTP); importación desde Claude Desktop (o mcpo); su lista de herramientas se guarda en `data/mcp_tools.json`, así que se arrancan solo al usarlos y se paran tras 5 minutos sin uso. Las de solo lectura no preguntan; el resto, la primera vez.
- Ajustes › Herramientas: tarjetas Herramientas propias, Servidores MCP y Secretos.

## Fase 4 · Conversación avanzada

**Respuestas largas**

- ~~Hoja de lectura~~ (hecho el 6-dic): si pides código, una lista, unos pasos o un texto para guardar, dice una o dos frases y el contenido va entre ``` a una hoja en la pantalla (no se lee en voz alta); una respuesta muy larga también sale en la hoja. Con formato, copiar, guardar como nota y cerrar (en todas las pantallas). Falta, si se quiere: «léemela entera».
- Los cuentos se leen enteros, como ahora.

**Más frases fijas**: "repite", "deshaz eso", ~~"piénsalo bien"~~ (hecho: con el razonamiento del modelo) y ~~"está mal"~~ (hecho: lo admite y vuelve a responder con las herramientas de la pregunta).

**Documentos ("Lo que sabe")**

- ~~Carpetas tuyas indexadas~~ (hecho el 6-dic, `knowledge.py`, como la etapa 19 del asistente de K-Desktop, `git show fedf695d^:src/KDesktop.Assistant.Tools/Knowledge/`): carpetas y archivos sueltos, búsqueda mixta por palabras (BM25) y significado, con documento y página; OCR de imágenes y PDF escaneados; lee poco a poco y espera mientras hablas con ella o un juego ocupa la pantalla. Ajustes › Lo que sabe.

## Fase 5 · Voz y presencia

- ~~Detector propio de la palabra de activación~~ (descartado el 6-dic: la palabra sigue siendo «Echo», como ahora).
- **Bajar el volumen de lo demás** mientras te escucha y mientras habla. Se restaura siempre, aunque algo falle.
- ~~**Servidor web en el propio programa**~~ (hecho): la pantalla y los ajustes en el navegador, en este PC o en tu red local (sin clave). La voz suena en una sola pantalla.
- **App de Android**: hablarle con el micro del móvil y que suene en el móvil, como la app de K-Desktop.
  - Ya preparado en el núcleo: entra por la red local o por el VPS, se anuncia como pantalla (`screen`) y puede quedarse con la voz (`take_voice`).
  - ~~Hablarle desde el navegador del móvil~~ (hecho el 6-dic): botón de hablar en la página (`ui/talk.js`): toca, habla y se envía solo al callarte; Parakeet lo transcribe en el núcleo. Necesita https (el VPS) o localhost.
  - ~~Escucha continua desde el móvil~~ (hecho el 6-dic): «Escuchar siempre desde aquí» en su menú; cada frase se corta por su silencio y el núcleo decide como con el micro del PC (su nombre).
  - Falta: la app en sí (aparcada por ahora).

## ~~Fase 6 · Avatares~~

Descartada el 6-dic: solo habrá un avatar, Echo.

## Pendiente, transversal

- ~~**El micro del móvil**~~ (hecho el 6-dic, en KobaNet): no era Caddy (la `Permissions-Policy` que bloquea el micro la pone Authelia solo en su propio inicio de sesión). Era el marco de KobaNet: el hub abre los servicios en un `iframe` sin `microphone` en `allow`, y la app de Android no pedía el micro. Ahora el marco deja micro y sonido, y KobaNet para Android 1.0.1 lo pide la primera vez (solo para las páginas del dominio).
- ~~Un hueco más para los turnos con herramientas~~ (hecho el 6-dic): la entrada del avatar de Llama-Swap tuvo `--parallel 3` (vuelta a `--parallel 2` a las 11:15, ver abajo) (copia en `config.yaml.bak-2026-12-06-avatar-parallel3`). Con `--kv-unified` no gasta más VRAM, y Radio Slop no usa Llama-Swap. La petición de herramientas reaprovecha a veces su caché (de 0,83 a 0,44 s leyendo); cuando cambian las herramientas ofrecidas, no.
- **Memoria de la gráfica** (6-dic, 11:15): con `--parallel 3` y 32k, el modelo (9,1 GB), Libra (1,8 GB) y Windows (1,1 GB) pasaban de 12 GB; unos 600 MB iban a la RAM y el modelo casi se paraba (44 palabras en 7 min). El usuario eligió volver a `--parallel 2` y bajar a 24k (copia en `config.yaml.bak-2026-12-06-avatar-p2-24k`): el modelo ocupa 8,3 GB y quedan ~1,4 GB libres con la voz cargada.

- Turnos con herramientas más rápidos: hoy son 3,5–5 s hasta la respuesta, y «un momento…» suena antes.
- **Parakeet** entiende mal al usuario, sobre todo con erre y con nombres («Cron» por Chrome, «Ain» por AIMP, «damas» por ramas). Plan propuesto:
  1. medir con su voz: guardar el audio de cada frase con lo entendido y corregir 50–100 en Ajustes (necesita su permiso para grabar);
  2. corregir nombres conocidos por cómo suenan (su nombre, programas, comandos de K-Desktop, reproductores);
  3. según la medida: Whisper large-v3-turbo (admite una lista de palabras esperadas) o Canary, solo o detrás de Parakeet cuando dude; o afinar Parakeet con su voz.
- ~~Cortes en su forma de hablar~~ (hecho el 5-dic: se recorta el silencio de Libra y la pausa sale de la puntuación). Falta su opinión.
- ~~El modelo a veces escribe en vez de llamar a la herramienta~~ (mirado el 6-dic): pasa cuando ninguna de las herramientas ofrecidas sirve (la elección por significado traía comandos de K-Desktop sin relación). Ahora: comandos de K-Desktop solo si se nombran, la búsqueda web cuando dice que no tiene la información, «busca…» siempre trae la búsqueda, y de lo que escriba en vez de llamar solo se dicen dos frases.
- ~~Nombres por cómo suenan~~ (paso 2 de Parakeet, hecho el 6-dic: `sounds.py`): al abrir o cerrar programas y elegir reproductor («cron» → Chrome, «ain» → AIMP, «estim» → Steam).
