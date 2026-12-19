<div align="center">

# 🔮 Echo

**Un compañero de IA local con cara, voz y conversación.**

Le hablas en el idioma que quieras y te contesta hablando en el de su voz: inglés, español o cualquiera de los 16 de Libra.<br>
Mientras tanto, una cara de luz en la pantalla escucha, piensa, habla con la boca sincronizada y pone emociones.

**Español** · [English](README.en.md)

![La cara de Echo](docs/images/echo.jpg)

</div>

Todo funciona en local: el reconocimiento de voz, la voz y el LLM (a través de un servidor compatible con OpenAI, como Llama-Swap o llama.cpp).

## Qué hace

- **Conversación por voz.** Escucha el micrófono, detecta cuándo hablas (Silero VAD), lo transcribe con Parakeet v3 y responde en streaming. Empieza a hablar en cuanto tiene la primera frase.
- **Tres formas de llamarla** (Ajustes › Escucha):
  - **Híbrido**, el modo por defecto: la llamas por su nombre («Echo, …», «Oye Echo, …» o «…, Echo?») y, cuando termina de responder, sigue escuchando unos segundos sin que repitas el nombre.
  - **Solo por su nombre.**
  - **Charla continua**: todo lo que digas es para ella.
- **Interrumpirla**: di su nombre mientras habla, o «para», «calla» (la cortan sin pasar por la IA). Otras voces de la sala, un vídeo o su propia voz no la cortan. En charla continua, o con «Cortarla mientras habla: Hablándole» en Ajustes, basta con hablarle por el micro del PC.
- **No se oye a sí misma ni a lo que suena en el PC.** El micro pasa por el cancelador de eco del propio Windows (el de Teams o Discord), que quita todo lo que suena por los altavoces, de cualquier programa. Si un micro no lo ofrece, usa el de Echo (Speex con la señal de los altavoces). Como red de seguridad, además compara las palabras con lo que suena.
- **Voz con emociones, en 16 idiomas.** Usa Libra TTS (8 voces, con efecto anime WORLD opcional). Cada frase lleva una etiqueta de emoción que elige el estilo de la voz y la expresión de la cara. Una revisión sin IA corrige la etiqueta cuando las palabras lo dejan claro (una disculpa es triste, una buena noticia alegre).
- **Voces guardadas.** Ajusta idioma, voz, ritmo, tono y timbre, y guárdalo con un nombre para elegirlo después de un clic.
- **Baja el volumen de lo demás** mientras te escucha y habla. Así, con un vídeo de fondo, tu frase termina cuando callas tú. Al llamarla por su nombre a secas te contesta «¿Sí?» al momento.
- **Tres caras.** Una cara de pantalla (ojos y boca de luz), un núcleo de energía con cara y el núcleo clásico (la primera esfera de luz, con anillos que ondulan con su voz).
- **Tres modos.** A pantalla completa, en una ventana normal o flotando sobre el escritorio. **F** alterna entre pantalla completa (en el monitor donde está la ventana) y ventana.
- **Interfaz en español o inglés** (ES/EN en Ajustes o en el menú).
- **Memoria.** Recuerda lo que le cuentas de ti y lo tiene presente cuando viene a cuento (por significado, también entre español e inglés). Aprende sola después de cada charla, o se lo pides: «recuerda que…», «olvida lo de…», «¿qué sabes de mí?».
- **Herramientas, controladas desde fuera del modelo** (ver [docs/herramientas.md](docs/herramientas.md)):
  - temporizadores y recordatorios que sobreviven a reinicios y aparecen en el HUD;
  - el tiempo, cálculos, unidades y monedas;
  - buscar en internet y leer páginas;
  - abrir y cerrar programas y webs, el volumen, qué suena y controlarlo, «pon música» (abre el reproductor si no está abierto y comprueba que suena), el estado del PC, bloquearlo;
  - archivos: buscarlos (con el índice de Windows), abrirlos y leerlos (Word, PDF también escaneados, Excel, PowerPoint, imágenes…);
  - la pantalla: leer lo que pone (con el OCR de Windows) y hacer capturas; el portapapeles;
  - lo que tienes seleccionado en cualquier programa: traducirlo, corregirlo, resumirlo, cambiarle el tono, acortarlo…;
  - notas;
  - las tuyas en JSON, servidores MCP y los comandos de K-Desktop.
  Lo habitual va por frases fijas, sin IA. A la IA solo le llegan las 2–5 herramientas que vienen a cuento, y en una charla ninguna. Lo que dice que ha hecho se comprueba. Lo arriesgado pregunta antes, y «deshaz eso» deshace.
- **Lo que sabe.** Le das carpetas o archivos y los lee poco a poco (también PDF escaneados y fotos de papeles); luego responde con lo que pone en tus documentos y te dice en cuál y en qué página. Busca por palabras y por significado.
- **General**: iniciar con Windows, iniciar minimizado, aparecer cuando habla, atajos para mostrarla y para hablarle sin decir su nombre.
- **La conversación sigue tras reiniciar.** Tras unas horas sin hablar empieza un tema nuevo, pero los recuerdos se quedan.
- **Ajustes**: general, avatar (nombre, historia y personalidad), pantalla, voz, escucha, cerebro, herramientas, conexiones, memoria (ver, buscar, editar y borrar recuerdos), lo que sabe, notas y actividad.

## Cómo está hecho

```
 micrófono + loopback de altavoces
        │
┌───────▼──────────────────────────┐   WebSocket 127.0.0.1:8770   ┌──────────────────────────┐
│ core/  (Python 3.12, uv)         │ ───────────────────────────► │ app/ + ui/  (Electron)   │
│  cancelación de eco → VAD        │   estados, frases con audio, │  caras en WebGL 2        │
│  → Parakeet (STT) → LLM          │   visemas, emociones         │  reproduce el audio      │
│  → Libra (TTS) + efecto + visemas│ ◄─────────────────────────── │  y mueve la boca         │
└──────────────────────────────────┘   qué está sonando, texto,   └──────────────────────────┘
                                        ajustes
```

- **`core/`** (Python 3.12, gestionado con `uv`) hace todo el audio y la IA. Ver [docs/protocol.md](docs/protocol.md).
- **`app/`** (Electron) abre la ventana, arranca el núcleo, la bandeja y los ajustes.
- **`ui/`** (HTML + JavaScript, sin compilación) contiene la pantalla y las caras. Es una página web normal: el núcleo la sirve también en `http://localhost:8770/` para verla en el navegador.

## Requisitos

- Windows 10/11 con una gráfica NVIDIA (CUDA 13). Libra usa unos 2 GB de VRAM.
- [K-Lab](https://gitea.kobayashi82.net/Kobayashi82/K-Lab): su servicio de voz (Libra y Parakeet, en el puerto 8082) la hace hablar y oír.
- [uv](https://docs.astral.sh/uv/) y Node.js.
- Un servidor LLM compatible con OpenAI. Por defecto, Llama-Swap en `http://localhost:8082/v1` con el modelo `strata-qwen4-35b-a3b-shared:nothink` (Qwen4 35B A3B servido por Strata). Si no responde, Echo lo arranca con el comando configurado.

## Instalación

```sh
cd core && uv sync          # entorno de Python (Silero, Paradee...)
cd ../app && npm install    # Electron
```

Los modelos van en `models/` (no están en el repo). Dentro de K-Lab (`K-Lab\Texto\Echo`) se usan los de `K-Lab\Modelos`:

- `models/libra/` es [Ekam/Libra-TTS](https://huggingface.co/Ekam/Libra-TTS) (Apache 2.0).
- `models/parakeet-v3/` se descarga solo la primera vez (Parakeet TDT 0.6B v3, int8, de onnx-asr).
- `models/embeddinggemma/` también se descarga sola la primera vez: [EmbeddingGemma-300m](https://huggingface.co/onnx-community/embeddinggemma-300m-ONNX), cuantizado, para el significado.

## Uso

- Doble clic en **`Echo.vbs`**, o `npm start` dentro de `app/`.
- Atajos en la pantalla:
  - **T** o **Enter**: escribirle.
  - **M**: silenciar el micrófono.
  - **Espacio**: cortarla.
  - **F**: pantalla completa o ventana.
  - **O**: ajustes.
  - **Esc**: ocultar.
- Los botones aparecen arriba al mover el ratón. El botón derecho abre su menú (ocultar, escribirle, modo, cara, micro, ajustes, idioma, reiniciar el núcleo, salir); el icono de la bandeja tiene lo mismo.

### En el navegador

Con Echo abierto, **`http://localhost:8770/`** muestra la misma pantalla y **`/settings.html`** los mismos ajustes. Todo va por el núcleo: lo que cambias en el navegador o en la app se ve al momento en el otro y queda guardado. El botón de silenciar es de cada uno: en la app silencia el micro del PC; en un navegador o un móvil, solo el micro de esa página.

- Su voz suena en **una sola pantalla**: aquella desde la que le hablas o escribes; si le hablas al micro del PC, en la app. Las demás mueven la boca en silencio.
- **Hablarle desde el móvil u otro PC**, con el botón del micro y sin decir su nombre:
  - **Un toque**: una conversación. Envía lo que dices al callarte y, cuando responde, sigue escuchando sin el nombre; si la dejas un rato sin hablarle, termina y el micro se cierra. Otro toque mientras te espera la termina.
  - **Mantenerlo pulsado**: una sola frase. Se envía al soltar y el micro se cierra.
  - **Escuchar siempre** (en su menú, con pulsación larga o botón derecho; se recuerda en ese dispositivo): el micro queda abierto como el del PC y la llamas por su nombre. Viene apagado. Si el PC y el móvil oyen la misma frase, cuenta una vez. El micro del navegador necesita https (el VPS) o localhost.
- La primera vez, el navegador pide un clic para dejar sonar el audio.
- **Desde internet**, con tu dominio: activa «Desde internet, por tu VPS» en la misma tarjeta. Lo que llega del VPS por WireGuard (10.0.0.1) ya ha pasado por Authelia y entra.
- **Otros dispositivos de tu red** (móvil, tablet): actívalo en Ajustes › General › Navegador y abre la dirección que aparece allí (http://IP-del-PC:8770/). Sin clave: entra cualquier dispositivo de tu red local; desde internet solo por el VPS.

La configuración se guarda en `config/config.json`, solo con lo que cambias respecto a los valores por defecto. Lo que aprende y hace va a `data/`: memoria, conversación, actividad y la caché de significados. Los registros van a `logs/core.log`.

## Estructura

```
Echo.vbs            lanzador sin consola
app/                Electron: ventanas, bandeja, arranque del núcleo
ui/                 index.html (pantalla), settings.html, lipsync.js, faces/
core/echo/          server.py (turnos, WebSocket), web.py (páginas en el navegador y quién puede entrar), listen.py (micrófono + VAD), wincapture.py (cancelación de eco de Windows), aec.py (la de Speex),
                    voice.py (Libra + efecto + visemas), klabvoice.py (la voz y el oído, en K-Lab), voicefx.py, align.py, tts.py (Paradee: fonemas y duraciones),
                    config.py (ajustes y avatar), brain.py, turn.py, quick.py (frases fijas), claims.py (lo que dice que ha hecho), emotion.py, memory.py, meaning.py (EmbeddingGemma),
                    knowledge.py (lo que sabe), doctext.py (el texto de los documentos), tools/ (herramientas, MCP, escritorio y archivos)
core/bin/           speexdsp.dll
core/tools/         pruebas manuales: chat_test, selftalk_test, listen_live, echo_live, echo_test
docs/               protocolo, herramientas y hoja de ruta (plan.md)
```

## Hoja de ruta

- Medir y mejorar cómo te entiende Parakeet con tu voz (grabaciones corregidas; Whisper, Canary o afinarlo).
- App de Android para hablarle con el micro del móvil y oírla allí (como la de K-Desktop).
