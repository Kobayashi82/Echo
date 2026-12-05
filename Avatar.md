# K-Avatar — Especificación del proyecto

> Documento para trabajar con Claude Code. Léelo entero antes de empezar.
> Trabaja **por fases**. No pases a la siguiente sin cumplir los criterios de aceptación.
> Ante cualquier decisión de diseño no cubierta aquí, **pregunta antes**.
> Este documento es un **borrador** escrito sin todo el contexto: si algo no cuadra, se pregunta y se corrige.

---

## 1. Qué es

Darle **cara y expresividad a mi IA local**: un personaje 3D (VRM, hecho por mí en VRoid Studio)
que vive **sobre el escritorio de Windows** como *Lander* (ventana transparente, siempre encima),
me escucha, piensa, me responde hablando con la boca sincronizada y expresa emociones.

Prioridades, en este orden:
1. **Que parezca vivo**: la animación (parpadeo, mirada, respiración, transiciones) importa más que el modelo.
2. **Baja latencia**: conversación fluida.
3. **Poco consumo**: la VRAM es para el LLM; el avatar y la voz deben ser casi gratis.

### Entorno
- PC Windows 11 (PADRE): Ryzen 7 7800X3D, RTX 4070 Super 12 GB, 64 GB RAM.
- **Autocontenido**: el core instala y carga **su propio Parakeet v3 (STT) y su propio Paradee (TTS)**, en su entorno `uv`.
  No depende de las instalaciones que ya tengo en el PC.
- **LLM externo**: el que ya tengo (Bonsai, llama.cpp, servidor compatible con OpenAI). URL y modelo configurables.
  Ojo: ese servidor también lo usa Radio Slop; no usarlo para pruebas sin avisarme antes.
- Gestor de paquetes Python: `uv`.
- Tengo un Voice Assistant propio (PWA + backend FastAPI, conectado a Open WebUI por Socket.IO).
  K-Avatar es **independiente**, pero el protocolo (§4) debe permitir que en el futuro el Voice Assistant lo controle.
- Repo en mi Gitea: `gitea.kobayashi82.net/Kobayashi82/K-Avatar`.

---

## 2. Arquitectura

```
 Micrófono
    │
┌───▼─────────────────────────────┐        WebSocket (localhost)        ┌──────────────────────────────┐
│ k-avatar-core (Python, uv)      │ ──────────────────────────────────► │ k-avatar-app (Electron)      │
│  VAD → Parakeet (STT)           │   estados, emociones, audio PCM,    │  three.js + @pixiv/three-vrm │
│  → LLM (llama.cpp, streaming)   │   pista de visemas con tiempos      │  ventana transparente        │
│  → troceo en frases             │ ◄────────────────────────────────── │  reproduce audio y anima     │
│  → TTS (Paradee) + fonemas      │   eventos: reproducción, clics...   │                              │
└─────────────────────────────────┘                                     └──────────────────────────────┘
```

- **Core** (Python): todo el audio y la IA. Expone un WebSocket en `127.0.0.1`.
- **App** (Electron + three.js + three-vrm): solo pinta y reproduce. No sabe nada de IA.
- El audio lo reproduce **la app**, para que boca y sonido usen el mismo reloj (`AudioContext.currentTime`).

---

## 3. Core (Python)

### 3.1 Escuchar
- Captura del micrófono + **VAD** (Silero VAD) para detectar el principio y el final de la frase.
- Alternativa configurable: pulsar para hablar con una tecla global.
- Transcripción con **Parakeet**. Si permite streaming, usarlo; si no, transcribir al final del segmento.
- **Idiomas**: yo hablo en español o en inglés (sin avisar), así que hace falta Parakeet **v3** (multilingüe). La IA responde **siempre en inglés**.
- Mientras hablo, enviar la energía de mi voz a la app (para que el avatar "asienta" mientras escucha).

### 3.2 Pensar
- LLM: el externo (§1), vía endpoint compatible con OpenAI, **en streaming**.
- Prompt de sistema con personalidad configurable (archivo aparte) y la instrucción de marcar emociones con etiquetas al inicio de las frases:
  `[neutral] [feliz] [triste] [enfadado] [sorprendido] [pensativo] [dudando] [divertido]`.
- El parser separa etiquetas y texto: las etiquetas van a la app, el texto limpio al TTS.
- Respuestas cortas por defecto (es una conversación, no un ensayo).
- Responder **siempre en inglés**, aunque yo hable en español.
- Historial de conversación en memoria, con límite configurable.

### 3.3 Hablar
- Trocear el texto en frases según llega del LLM y sintetizar **frase a frase** para empezar a hablar cuanto antes.
- TTS principal: **Paradee** (Kokoro destilado, ~8 MB, CPU).
  - Voz: **`af_heart`** (inglés americano). Primero verificar que Paradee la tiene; si no, avisarme antes de seguir.
  - Obtener **los tiempos de cada fonema**: Paradee mantiene la arquitectura de Kokoro, así que su predictor de duraciones da los frames por fonema. Convertir a milisegundos.
- **Interfaz de TTS intercambiable** (`synthesize(text) -> (pcm, sample_rate, [(phoneme, start_ms, end_ms)])`) con adaptadores:
  1. **Paradee** (por defecto). Probar primero que da las duraciones de los fonemas.
  2. **Kokoro**, solo si Paradee no da las duraciones de los fonemas. Instalado en el entorno del core.
  3. Visemas estimados a partir del audio (energía + bandas de frecuencia), como último recurso.
- Conversión **fonema → visema** en el core (§5.2), y envío a la app de: audio PCM + pista de visemas con tiempos.

### 3.4 Interrupción
- Si empiezo a hablar mientras el avatar habla: parar el audio, vaciar la cola de frases y cancelar la generación del LLM.

### 3.5 Latencia
- Objetivo: **desde que termino de hablar hasta que suena la primera palabra, < 1 s**.
- Medir y registrar cada etapa (VAD, STT, primer token, primera frase sintetizada, inicio de reproducción).

---

## 4. Protocolo WebSocket (core ↔ app)

Mensajes JSON (el audio va en mensajes binarios con una cabecera pequeña, o en base64 si es más simple al principio).

Core → app:
```
{type:"state", value:"idle"|"listening"|"thinking"|"speaking"}
{type:"user_energy", value:0..1}                  // mientras escucha
{type:"emotion", name:"feliz", intensity:0..1}
{type:"utterance", id, sample_rate, visemes:[{v:"aa", start_ms, end_ms, weight}], text}
<binario: id + PCM16 mono>
{type:"stop"}                                      // interrupción
```
App → core:
```
{type:"playback_started"|"playback_ended", id}
{type:"clicked"}                                   // clic en el avatar (p. ej. empezar a escuchar)
```
Documentar el protocolo en `PROTOCOL.md`: es la puerta para que otros programas (Voice Assistant, Radio Slop…) usen el avatar.

---

## 5. App (Electron)

### 5.1 Ventana
- Sin marco, **transparente**, siempre encima, sin icono en la barra de tareas, con icono en la bandeja.
- **Click-through salvo sobre el avatar**: `setIgnoreMouseEvents(true, {forward:true})` y comprobar el alfa del píxel bajo el cursor para activar los clics solo encima del personaje.
- Se puede arrastrar y escalar. Recuerda la posición.
- Ojo con GPU NVIDIA: si la ventana sale con fondo negro en vez de transparente, documentar la solución.
- Bajar a ~15 FPS o pausar el render si hay una app a pantalla completa (juegos, MSFS).

### 5.2 Boca (lip sync)
- Mapeo de fonemas a los visemas VRM estándar: `aa`, `ih`, `ou`, `ee`, `oh`, más **boca cerrada** para p/b/m y reposo en los silencios.
- **Coarticulación**: no saltar de visema en visema. Mezclar con ataque y relajación (~40–80 ms) y adelantar ligeramente la boca respecto al audio (~30–60 ms, configurable).
- Sincronizar con `AudioContext.currentTime`, no con temporizadores.
- **Perfect Sync (fase 6)**: si el modelo trae las 52 formas de ARKit, usar un mapeo más rico (`jawOpen`, `mouthFunnel`, `mouthPucker`, `mouthClose`, `mouthSmile_L/R`…). El código debe detectar qué formas tiene el modelo y elegir el mapeo.

### 5.3 Emociones
- Mapear las etiquetas a las expresiones VRM (`happy`, `angry`, `sad`, `relaxed`, `surprised`) y combinaciones propias (p. ej. *pensativo* = cejas + mirada arriba a un lado; *dudando* = ladeo de cabeza + media sonrisa).
- Transiciones suaves (200–400 ms), intensidad variable y vuelta gradual a neutral si no llegan etiquetas nuevas.
- La emoción no debe pelearse con la boca: limitar las expresiones que mueven la boca mientras habla.

### 5.4 Estados
| Estado | Comportamiento |
|---|---|
| `idle` | Vida en reposo (§5.5), mirada al cursor de vez en cuando |
| `listening` | Mira al frente, atento; pequeños asentimientos según mi energía de voz |
| `thinking` | Mira hacia arriba a un lado, cejas ligeramente fruncidas |
| `speaking` | Boca + emoción + gestos suaves de cabeza al ritmo de las frases |

### 5.5 Vida en reposo (lo más importante para la calidad)
- **Parpadeo** con intervalos aleatorios (2–6 s), a veces doble; más lento si está "relajado".
- **Movimientos rápidos de ojos** pequeños y frecuentes.
- **Mirada al cursor** (`screen.getCursorScreenPoint()`), con retardo y suavizado; no siempre.
- **Respiración** (pecho/hombros) y micro-movimiento de cabeza con ruido suave (Perlin/simplex).
- **Física del pelo y la ropa** (spring bones de VRM).
- Animaciones de reposo en VRMA (o Mixamo convertidas), mezcladas, no en bucle evidente.

### 5.6 Calidad de render
- MToon (el shader de VRM), antialiasing, `devicePixelRatio` real, buena iluminación de tres puntos y contorno si el modelo lo trae.
- Objetivo de consumo del avatar: **< 300 MB de VRAM** y poca GPU (es un personaje, no un juego).

### 5.7 Modelo
- El modelo es mío (VRoid Studio, exportado a **VRM 1.0**). Ruta configurable.
- Al cargar un modelo, leer y mostrar sus metadatos de licencia.
- Panel de depuración (oculto, con atajo) con deslizadores para probar cada visema, cada expresión y cada estado a mano.

---

## 6. Fases

### Fase 1 — Avatar vivo en el escritorio
Ventana transparente con click-through, carga del VRM, render de calidad y toda la vida en reposo (§5.5). Panel de depuración.
**Aceptación**: el avatar está en el escritorio parpadeando, respirando y mirando al cursor, sin robar clics fuera de él y con poco consumo.

### Fase 2 — Boca sincronizada
Core mínimo: texto fijo → Paradee → audio + fonemas → visemas → app. Coarticulación y sincronía.
**Aceptación**: frases de prueba en inglés con la boca bien sincronizada a simple vista (p/b/m cierran la boca).

### Fase 3 — Emociones y estados
Expresiones, combinaciones propias, transiciones y los cuatro estados, probables desde el panel de depuración.

### Fase 4 — Cerebro
Micrófono + VAD + Parakeet + LLM en streaming + troceo en frases + etiquetas de emoción. Medición de latencias.
**Aceptación**: conversación por voz de varios turnos con < 1 s hasta la primera palabra.

### Fase 5 — Conversación completa
Todo unido: estados automáticos, asentir mientras escucha, interrupción, historial, personalidad configurable.

### Fase 6 — Pulido
Perfect Sync si el modelo lo soporta, más animaciones VRMA, gestos al hablar, atajo global, inicio con Windows,
y `PROTOCOL.md` cerrado para que el Voice Assistant u otros programas puedan usar el avatar.

---

## 7. Fuera de alcance (por ahora)
- Modelado o edición artística del personaje (lo hago yo en VRoid Studio).
- Caras realistas generadas por IA (LivePortrait y similares).
- Versión para móvil o navegador.
