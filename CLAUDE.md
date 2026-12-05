# Echo — notes for Claude

Local AI companion: a face on screen that listens, thinks (external LLM) and talks. See README.md (Spanish, for the user) and docs/protocol.md.

## Layout
- `core/` Python 3.12 managed with **uv** (run things with `uv run` from `core/`). Package `echo`:
  - `server.py`: Core, the WebSocket server on 127.0.0.1:8770, turns, LLM streaming, sentence split, barge-in.
  - `listen.py`: mic and Silero VAD, with segment stats.
  - `aec.py`: Speex echo cancellation with the WASAPI loopback reference and the double-talk gain.
  - `voice.py`: Libra TTS, the WORLD anime effect from `voicefx.py`, and visemes via `align.py` and `tts.py` (Paradee, used only for G2P and durations).
  - `config.py`: defaults, the avatar card, and `system_prompt()`.
- `app/`: Electron main process. It spawns `uv run python -m echo.server` unless port 8770 is already up, and serves `ui/` through the `echo://` protocol. It also owns the tray, the settings window, and full-screen vs desktop mode.
- `ui/`: plain ES modules with no build step. `index.html` is the screen, `lipsync.js` holds the Speaker queue and mouth, and `faces/` holds `screenface.js` (face 1) and `orbface.js` (face 2).
- Not in git: `models/` (libra, parakeet-v3), `config/`, `logs/`, `core/tools/clips/`.

## Conventions
- UI text and commit messages are in Spanish. Code, comments and identifiers are in English.
- The avatar always answers in **English**. The user speaks Spanish or English.
- Listening modes (`mic.mode`): `wake`, `hybrid` or `open`. `called()` in server.py matches her name by sound, either at the start or after a final comma. Her name interrupts her in every mode. `STOP_WORDS` stop her without the LLM.
- Every LLM sentence starts with an emotion tag. `STYLE_FOR_EMOTION` in voice.py maps it to a Libra style.
- `config.save()` stores only the values that differ from `DEFAULTS`. Add new settings to `DEFAULTS`.
- Avatar identity (name, backstory, personality) lives in `cfg["avatar"]`. Speaking rules live in `config.RULES`.

## Testing and hardware: important
- The LLM (Llama-Swap at localhost:8082) is shared with the user's other projects (Radio Slop).
  - **Warn before tests that load Bonsai or use a lot of GPU.**
  - Leave Radio Slop running.
- Tell the user when a test uses the mic or the speakers.
- After testing, **stop what you started**: the core on port 8770, Electron, any page servers.
- Manual tools are in `core/tools/`:
  - `chat_test.py`: a text client. It mutes the mic.
  - `selftalk_test.py`: plays clips through the speakers. She must not hear herself.
  - `listen_live.py`: listen only.
  - `echo_live.py` / `echo_test.py`: echo cancellation measurements.
  - To regenerate the clips, run `uv run python -m echo.voice`.
- Useful log check: `grep -a "user:\|dropped\|barge\|ignored\|latency" logs/core.log`.

## Hardware
RTX 4070 Super 12 GB. Bonsai 2.5 is hybrid (1 attention layer in 4): KV is about 35 KB per token. The avatar entry runs at 32k ctx, about 8 GB. Libra uses about 1.8 GB.
