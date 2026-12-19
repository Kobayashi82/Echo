<div align="center">

# 🔮 Echo

**A local AI companion with a face, a voice and a conversation.**

Talk to her in any language and she answers out loud in her voice's language: English, Spanish or any of Libra's 16.<br>
Meanwhile, a face of light on the screen listens, thinks, talks with a lip-synced mouth and shows emotions.

[Español](README.md) · **English**

![Echo's face](docs/images/echo.jpg)

</div>

Everything runs locally: speech recognition, the voice and the LLM (through an OpenAI-compatible server, such as Llama-Swap or llama.cpp).

## Features

- **Voice conversation.** She listens to the microphone, detects when you speak (Silero VAD), transcribes it with Parakeet v3 and answers in streaming. She starts talking as soon as she has the first sentence.
- **Three ways to call her** (Settings › Listening):
  - **Hybrid**, the default: call her by name («Echo, …», «Hey Echo, …» or «…, Echo?») and, when she finishes answering, she keeps listening for a few seconds without you repeating her name.
  - **Name only.**
  - **Open chat**: everything you say is for her.
- **Interrupt her**: say her name while she talks, or «stop», «quiet» (they cut her off without going through the AI). Other voices in the room, a video or her own voice don't cut her off. In open chat, or with «Cut her off while she talks: By talking» in Settings, just talking to her through the PC's mic is enough.
- **She doesn't hear herself or whatever plays on the PC.** The mic goes through Windows' own echo canceller (the one Teams or Discord use), which removes everything coming out of the speakers, from any program. If a mic doesn't offer it, she uses her own (Speex with the speaker signal). As a safety net, she also compares the words with what is playing.
- **A voice with emotions, in 16 languages.** She uses Libra TTS (8 voices, with an optional WORLD anime effect). Every sentence carries an emotion tag that picks the voice style and the face's expression. A check without AI fixes the tag when the words make it clear (an apology is sad, good news is happy).
- **Saved voices.** Adjust language, voice, pace, pitch and timbre, and save it under a name to pick it later with one click.
- **Turns everything else down** while she listens and talks. So, with a video in the background, your sentence ends when you stop talking. Call her by name alone and she answers «Yes?» right away.
- **Three faces.** A screen face (eyes and mouth of light), an energy core with a face, and the classic core (the first sphere of light, with rings rippling with her voice).
- **Three modes.** Full screen, in a normal window or floating over the desktop. **F** switches between full screen (on the monitor the window is on) and window.
- **Interface in Spanish or English** (ES/EN in Settings or in the menu).
- **Memory.** She remembers what you tell her about yourself and keeps it in mind when it's relevant (by meaning, also across Spanish and English). She learns by herself after each chat, or you ask her: «remember that…», «forget about…», «what do you know about me?».
- **Tools, controlled from outside the model** (see [docs/herramientas.md](docs/herramientas.md), in Spanish):
  - timers and reminders that survive restarts and show up in the HUD;
  - the weather, calculations, units and currencies;
  - web search and reading pages;
  - opening and closing programs and websites, the volume, what's playing and controlling it, «play some music» (opens the player if it isn't open and checks that it plays), the PC's status, locking it;
  - files: finding them (with Windows' index), opening and reading them (Word, PDF scanned too, Excel, PowerPoint, pictures…);
  - the screen: reading what it says (with Windows' OCR) and taking screenshots; the clipboard;
  - what you have selected in any program: translating, correcting, summarizing it, changing its tone, shortening it…;
  - notes;
  - your own in JSON, MCP servers and K-Desktop's commands.
  The usual things go through fixed phrases, without AI. The AI only gets the 2–5 tools that are relevant, and none in a plain chat. What she says she has done is checked. Risky things ask first, and «undo that» undoes.
- **What she knows.** Give her folders or files and she reads them bit by bit (scanned PDFs and photos of papers too); then she answers with what your documents say and tells you which one and which page. She searches by words and by meaning.
- **General**: start with Windows, start minimized, show up when she talks, hotkeys to show her and to talk to her without saying her name.
- **The conversation carries on after a restart.** After a few hours without talking she starts a new topic, but the memories stay.
- **Settings**: general, avatar (name, backstory and personality), display, voice, listening, brain, tools, connections, memory (view, search, edit and delete memories), what she knows, notes and activity.

## How it's built

```
 microphone + speaker loopback
        │
┌───────▼──────────────────────────┐   WebSocket 127.0.0.1:8770   ┌──────────────────────────┐
│ core/  (Python 3.12, uv)         │ ───────────────────────────► │ app/ + ui/  (Electron)   │
│  echo cancellation → VAD         │   states, sentences + audio, │  faces in WebGL 2        │
│  → Parakeet (STT) → LLM          │   visemes, emotions          │  plays the audio         │
│  → Libra (TTS) + effect + visemes│ ◄─────────────────────────── │  and moves the mouth     │
└──────────────────────────────────┘   what's playing, text,      └──────────────────────────┘
                                        settings
```

- **`core/`** (Python 3.12, managed with `uv`) does all the audio and the AI. See [docs/protocol.md](docs/protocol.md).
- **`app/`** (Electron) opens the window, starts the core, the tray and the settings.
- **`ui/`** (HTML + JavaScript, no build step) holds the screen and the faces. It's a normal web page: the core also serves it at `http://localhost:8770/` to view it in a browser.

## Requirements

- Windows 10/11 with an NVIDIA GPU (CUDA 13). Libra uses about 2 GB of VRAM.
- [K-Lab](https://gitea.kobayashi82.net/Kobayashi82/K-Lab): its voice service (Libra and Parakeet, port 8082) makes her talk and hear.
- [uv](https://docs.astral.sh/uv/) and Node.js.
- An OpenAI-compatible LLM server. By default, Llama-Swap at `http://localhost:8082/v1` with the model `strata-qwen4-35b-a3b-shared:nothink` (Qwen4 35B A3B served by Strata). If it doesn't answer, Echo starts it with the configured command.

## Installation

```sh
cd core && uv sync          # Python environment (Silero, Paradee...)
cd ../app && npm install    # Electron
```

The models go in `models/` (they're not in the repo). Inside K-Lab (`K-Lab\Texto\Echo`) the ones in `K-Lab\Modelos` are used:

- `models/libra/` is [Ekam/Libra-TTS](https://huggingface.co/Ekam/Libra-TTS) (Apache 2.0).
- `models/parakeet-v3/` downloads by itself the first time (Parakeet TDT 0.6B v3, int8, from onnx-asr).
- `models/embeddinggemma/` also downloads by itself the first time: [EmbeddingGemma-300m](https://huggingface.co/onnx-community/embeddinggemma-300m-ONNX), quantized, for meaning.

## Usage

- Double-click **`Echo.vbs`**, or `npm start` inside `app/`.
- Shortcuts on the screen:
  - **T** or **Enter**: type to her.
  - **M**: mute the microphone.
  - **Space**: cut her off.
  - **F**: full screen or window.
  - **O**: settings.
  - **Esc**: hide.
- The buttons show up at the top when the mouse moves. Right-click opens her menu (hide, type to her, mode, face, mic, settings, language, restart the core, quit); the tray icon has the same.

### In the browser

With Echo open, **`http://localhost:8770/`** shows the same screen and **`/settings.html`** the same settings. Everything goes through the core: what you change in the browser or in the app shows up in the other one right away and is saved. The mute button is each one's own: in the app it mutes the PC's mic; in a browser or a phone, only that page's mic.

- Her voice plays on **a single screen**: the one you talk or write to her from; if you talk to the PC's mic, the app's. The others move the mouth silently.
- **Talking from the phone or another PC**, with the mic button and without her name:
  - **A tap**: a conversation. What you say is sent when you stop talking and, after she answers, she keeps listening without her name; leave her a while without talking and it ends and the mic closes. Another tap while she waits for you ends it.
  - **Holding it down**: a single sentence. It is sent when you let go and the mic closes.
  - **Always listen** (in her menu, with a long press or right-click; remembered on that device): the mic stays open like the PC's and you call her by name. Off unless you turn it on. If the PC and the phone hear the same sentence, it counts once. The browser's mic needs https (the VPS) or localhost.
- The first time, the browser asks for a click to let the audio play.
- **From the internet**, with your domain: turn on «From the internet, through your VPS» in the same card. What arrives from the VPS over WireGuard (10.0.0.1) has already passed Authelia and gets in.
- **Other devices on your network** (phone, tablet): turn it on in Settings › General › Browser and open the address shown there (http://PC-IP:8770/). No key: any device on your local network gets in; from the internet, only through the VPS.

The configuration is saved in `config/config.json`, only with what you change from the defaults. What she learns and does goes to `data/`: memory, conversation, activity and the meaning cache. The logs go to `logs/core.log`.

## Structure

```
Echo.vbs            launcher without a console
app/                Electron: windows, tray, starting the core
ui/                 index.html (screen), settings.html, lipsync.js, faces/
core/echo/          server.py (turns, WebSocket), web.py (browser pages and who may connect), listen.py (microphone + VAD), wincapture.py (Windows' echo cancellation), aec.py (Speex's),
                    voice.py (Libra + effect + visemes), klabvoice.py (her voice and ears, in K-Lab), voicefx.py, align.py, tts.py (Paradee: phonemes and durations),
                    config.py (settings and avatar), brain.py, turn.py, quick.py (fixed phrases), claims.py (what she says she did), emotion.py, memory.py, meaning.py (EmbeddingGemma),
                    knowledge.py (what she knows), doctext.py (documents' text), tools/ (tools, MCP, desktop and files)
core/bin/           speexdsp.dll
core/tools/         manual tests: chat_test, selftalk_test, listen_live, echo_live, echo_test
docs/               protocol, tools and roadmap (plan.md)
```

## Roadmap

- Measuring and improving how Parakeet understands your voice (corrected recordings; Whisper, Canary or fine-tuning it).
- Android app to talk to her with the phone's mic and hear her there (like K-Desktop's).
