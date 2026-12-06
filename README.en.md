<div align="center">

# 🔮 Echo

**A local AI companion with a face, a voice and a conversation.**

Talk to her in any language and she answers out loud in her voice's language: English, Spanish or any of Libra's 16.<br>
Meanwhile, a face of light on the screen listens, thinks, talks with a lip-synced mouth and shows emotions.

[Español](README.md) · **English**

</div>

Everything runs locally: speech recognition, the voice and the LLM (through an OpenAI-compatible server, such as Llama-Swap or llama.cpp).

## Features

- **Voice conversation.** She listens to the microphone, detects when you speak (Silero VAD), transcribes it with Parakeet v3 and answers in streaming. She starts talking as soon as she has the first sentence.
- **Three ways to call her** (Settings › Listening):
  - **Hybrid**, the default: call her by name («Echo, …», «Hey Echo, …» or «…, Echo?») and, when she finishes answering, she keeps listening for a few seconds without you repeating her name.
  - **Name only.**
  - **Open chat**: everything you say is for her.
- **Interrupt her**: say her name while she talks (in open chat, just talk). «Echo, stop» or «quiet» cut her off without going through the AI.
- **She doesn't hear herself or whatever plays on the PC.** The mic goes through Windows' own echo canceller (the one Teams or Discord use), which removes everything coming out of the speakers, from any program. If a mic doesn't offer it, she uses her own (Speex with the speaker signal). As a safety net, she also compares the words with what is playing.
- **A voice with emotions, in 16 languages.** She uses Libra TTS (8 voices, with an optional WORLD anime effect). Every sentence carries an emotion tag that picks the voice style and the face's expression.
- **Saved voices.** Adjust language, voice, pace, pitch and timbre, and save it under a name to pick it later with one click.
- **Turns everything else down** while she listens and talks. So, with a video in the background, your sentence ends when you stop talking. Call her by name alone and she answers «Yes?» right away.
- **Two faces.** A screen face (eyes and mouth of light) and an energy core with a face.
- **Three modes.** Full screen on the monitor you choose, in a normal window or floating over the desktop. **F** switches between full screen and window.
- **Interface in Spanish or English** (ES/EN in Settings or in the menu).
- **Memory.** She remembers what you tell her about yourself and keeps it in mind when it's relevant (by meaning, also across Spanish and English). She learns by herself after each chat, or you ask her: «remember that…», «forget about…», «what do you know about me?».
- **Tools, controlled from outside the model** (see [docs/herramientas.md](docs/herramientas.md), in Spanish):
  - timers and reminders that survive restarts and show up in the HUD;
  - the weather, calculations, units and currencies;
  - web search and reading pages;
  - opening programs and websites, the volume, what's playing and controlling it, the PC's status;
  - notes.
  The usual things go through fixed phrases, without AI. The AI only gets the 2–5 tools that are relevant, and none in a plain chat. What she says she has done is checked. Risky things ask first, and «undo that» undoes.
- **General**: start with Windows, start minimized, show up when she talks, hotkeys to show her and to talk to her without saying her name.
- **The conversation carries on after a restart.** After a few hours without talking she starts a new topic, but the memories stay.
- **Settings**: avatar (name, backstory and personality), display, voice, listening, brain, memory (view, search, edit and delete memories) and activity.

## How it's built

```
 microphone + speaker loopback
        │
┌───────▼──────────────────────────┐   WebSocket 127.0.0.1:8770   ┌──────────────────────────┐
│ core/  (Python 3.12, uv)         │ ───────────────────────────► │ app/ + ui/  (Electron)   │
│  echo cancellation → VAD         │   states, sentences + audio, │  faces in Canvas 2D      │
│  → Parakeet (STT) → LLM          │   visemes, emotions          │  plays the audio         │
│  → Libra (TTS) + effect + visemes│ ◄─────────────────────────── │  and moves the mouth     │
└──────────────────────────────────┘   what's playing, text,      └──────────────────────────┘
                                        settings
```

- **`core/`** (Python 3.12, managed with `uv`) does all the audio and the AI. See [docs/protocol.md](docs/protocol.md).
- **`app/`** (Electron) opens the window, starts the core, the tray and the settings.
- **`ui/`** (HTML + JavaScript, no build step) holds the screen and the faces. It's a normal web page: the core also serves it at `http://localhost:8770/` to view it in a browser.

## Requirements

- Windows 10/11 with an NVIDIA GPU (CUDA 13). Libra uses about 1.8 GB of VRAM.
- [uv](https://docs.astral.sh/uv/) and Node.js.
- An OpenAI-compatible LLM server. By default, Llama-Swap at `http://localhost:8082/v1` with the model `llama-bonsai2.5-27b-ptq1-avatar:nothink`. If it doesn't answer, Echo starts it with the configured command.

## Installation

```sh
cd core && uv sync          # Python environment (torch cu130, Libra, Paradee, Parakeet...)
cd ../app && npm install    # Electron
```

The models go in `models/` (they're not in the repo):

- `models/libra/` is [Ekam/Libra-TTS](https://huggingface.co/Ekam/Libra-TTS) (Apache 2.0).
- `models/parakeet-v3/` downloads by itself the first time (Parakeet TDT 0.6B v3, int8, from onnx-asr).
- `models/embeddinggemma/` also downloads by itself the first time: [EmbeddingGemma-300m](https://huggingface.co/onnx-community/embeddinggemma-300m-ONNX), quantized, for meaning.

## Usage

- Double-click **`Echo.vbs`**, or `npm start` inside `app/`.
- Shortcuts on the screen:
  - **T** or **Enter**: type to her.
  - **M**: mute the microphone.
  - **Space**: cut her off.
  - **Esc**: hide.
- Everything else is in the tray icon: mode, face, settings, restart the core and quit.

### In the browser

With Echo open, **`http://localhost:8770/`** shows the same screen and **`/settings.html`** the same settings. Everything goes through the core: what you change in the browser or in the app shows up in the other one right away and is saved (the muted mic too).

- Her voice plays on **a single screen**: the app's if it's open. The others move the mouth silently. With more than one open, a speaker button appears: press it and the voice moves to that one.
- The first time, the browser asks for a click to let the audio play.
- **From the internet**, with your domain: turn on «From the internet, through your VPS» in the same card. What arrives from the VPS over WireGuard (10.0.0.1) has already passed Authelia and gets in.
- **Other devices on your network** (phone, tablet): turn it on in Settings › General › Browser and open the address shown there (http://PC-IP:8770/). No key: any device on your local network gets in; from the internet, only through the VPS.

The configuration is saved in `config/config.json`, only with what you change from the defaults. What she learns and does goes to `data/`: memory, conversation, activity and the meaning cache. The logs go to `logs/core.log`.

## Structure

```
Echo.vbs            launcher without a console
app/                Electron: windows, tray, starting the core
ui/                 index.html (screen), settings.html, lipsync.js, faces/
core/echo/          server.py (turns, WebSocket), web.py (browser pages and who may connect), listen.py (microphone + VAD), aec.py (echo cancellation),
                    voice.py (Libra + effect + visemes), voicefx.py, align.py, tts.py (Paradee: phonemes and durations),
                    config.py (settings and avatar)
core/bin/           speexdsp.dll
core/tools/         manual tests: chat_test, selftalk_test, listen_live, echo_live, echo_test
docs/               protocol
```

## Roadmap

- Tools (in the style of K-Desktop's old assistant): timers, the weather, opening programs, JSON and MCP.
- Turning everything else down while she listens and talks.
- Wake word with its own detector (recording your voice, like K-Desktop), faster than waiting for the transcription.
- Several customizable avatars (name, backstory, voice, face).
- Android app to talk to her with the phone's mic and hear her there (like K-Desktop's).
