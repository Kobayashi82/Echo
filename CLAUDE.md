# Echo — notes for Claude

Local AI companion: a face on screen that listens, thinks (external LLM) and talks. See README.md (Spanish, the main one) and docs/protocol.md. README.en.md is its English translation: when README.md changes, change README.en.md the same way. Keep the centered header block of both.

## Layout
- `core/` Python 3.12 managed with **uv** (run things with `uv run` from `core/`). Package `echo`:
  - `server.py`: Core, the WebSocket server on 127.0.0.1:8770, turns, LLM streaming, sentence split, barge-in.
  - `listen.py`: mic and Silero VAD, with segment stats.
  - `wincapture.py`: the mic through **Windows' own echo canceller** (WASAPI Communications category + `IAcousticEchoCancellationControl`; COM interfaces defined from the Windows SDK headers). It is the main capture: about 54 dB of PC audio removed on this PC, any app, stereo. `aec_on` says whether Windows enabled it.
  - `aec.py`: the fallback Speex canceller with the WASAPI loopback reference and the double-talk gain. With the Windows capture it only tracks what plays (`system=True`), for `playing` and the text check.
  - `voice.py`: Libra TTS, the WORLD anime effect from `voicefx.py`, and visemes via `align.py` and `tts.py` (Paradee, used only for G2P and durations).
  - `config.py`: the defaults and the avatar card.
  - `prompts.py`: everything the model reads (rules, tool rules, context, retry notes), written in the voice's language: Spanish texts for a Spanish voice, English for every other voice. Small models answer in the language of their instructions. `turn.py` also stops a first sentence written in the other language and asks again.
  - `brain.py`: the conversation (persisted, new topic after `llm.new_topic_hours`), the instructions of each turn (with the date and the recalled memories), the fixed phrases and learning after each exchange.
  - `memory.py`: memories in English (recall by keywords plus meaning z-score, dedupe, grounding, capacity). `rules.py` holds the fixed phrases: «recuerda que», «olvida», «qué sabes de mí».
  - `meaning.py`: EmbeddingGemma-300m on CPU, with vectors cached in `data/vectors.npz`. Use the `document` kind for searches; `similar` has a high baseline of about 0.45.
  - `duck.py`: turns other programs down while she listens and talks. It saves the original volumes to data/ducked.json first and puts them back on the next start after a crash. The app asks the core to `shutdown` before killing it.
  - `turn.py`: one turn. The order is: fixed phrase (`quick.py` + `phrases.json`, from K-Desktop) → tool candidates by meaning (`tools/chooser.py`) → a one-letter decision (skipped when beyond doubt) → a tool turn (short prompt, ≤3 rounds/calls) or chat. Every sentence is checked by `claims.py` (what she says she did) and `emotion.py` (fixes the emotion tag when the words make it clear, without the LLM).
  - `tools/`: `builtin.py` (the tools), `runtime.py` (argument checks, asking first, activity, undo), `apps.ps1` (installed programs). `custom.py` (the user's JSON tools in data/tools, K-Desktop's format: http, script, kdesktop, routine; read again when saved), `mcp.py` (MCP servers by command or address, plain JSON-RPC; tool lists cached in data/mcp_tools.json, servers started on use and stopped when idle). `sounds.py` matches names by sound where a name is expected (programs, players). The data is in `notes.py` and `timers.py`. Web search goes through `ddgs` (user-approved), with Wikipedia's API as the fallback.
  - Her model is the **shared** Llama-Swap entry `llama-bonsai2.5-27b-ptq1-shared` (since 2026-12-08): `--parallel 3 --kv-unified`, 24k in total, one slot each for Echo, Radio Slop and Anyone, so side requests don't evict the chat's prompt cache. Bonsai is hybrid: a cache is only reused when the new prompt extends the cached one, so keep the system prompt and history byte-identical. The old `-avatar` entry is still in config.yaml, unused.
  - `gpu.py`: GPU Swap (E:\ProjectAI\GPU Swap, port 8095) shares the GPU with Radio Slop and Anyone. While she listens, thinks or talks she holds an «inmediata» turn (bonsai + libra), which cuts whatever runs in the background; at rest she lets it go. Libra stays loaded between turns and Echo reports it (`Voice.on_change`); GPU Swap asks for it back («suelta libra») when something else needs the room. Freeing her model (`Core.free_llm`: closing, `keep_minutes`, the HUD button) goes through GPU Swap, which leaves it if another program is using it; without GPU Swap the shared model is left to Llama-Swap's timeout. With a game or GPU Swap's pause she gets no turn and the screen says so (`note` `gpu_juego` / `gpu_pausa`). `gpuswap_cliente.py` is a copy of GPU Swap's `src/gpuswap/cliente.py`: update it by copying.
  - `web.py`: the same port serves `ui/` over HTTP (http://localhost:8770/). Who may connect: this PC by localhost or an IP, WebSockets only from Echo's pages; devices of the local network (private addresses) with `web.lan`, no key (lan off: `ui/lan-off.html`); the VPS (`web.proxy`, from `web.proxy_from` = 10.0.0.1 over WireGuard, Authelia in front) without it. https://echo.kobayashi82.net is the hub's route (KobaNet services.json → 10.0.0.2:8770). Toggling `web.lan`/`web.proxy` restarts the server.
  - Screens (`screen` message): every page that shows her plays the utterances, but only one is audible and reports playback (`voice_screen()`: the screen you last wrote or talked on (`voice_to`), the PC's mic sends it back to the app, else the first browser). A browser screen opened while the app runs is a silent mirror, so it is safe to test against the live core; one opened alone becomes the voice.
  - Talking from a browser (a phone): the talk button (`ui/talk.js`) records with the page's mic and sends the sentence whole (`talk_audio`); the core transcribes it and starts a turn without her name, and that screen takes the voice. Another device listens always by default (not localhost; «Always listen from here» in her menu, localStorage `echoAlways` 1/0) with the mic open and sends each sentence with `continuous`: decided by `_segment` like the PC's mic. Browsers allow the mic only on https or localhost.
  - The mic mute is per screen: the app's mutes the PC's mic (`mic.muted` in the config, kept across restarts; test clients mute with `"save": false`); a browser's mutes only that page's own mic (localStorage `echoMicOff`) and ignores the core's `muted`.
  - `knowledge.py`: «Lo que sabe», K-Desktop's stage 19 (git show fedf695d^:src/KDesktop.Assistant.Tools/Knowledge/): the user's folders and files, one JSON per document in data/knowledge/docs, BM25 + EmbeddingGemma (first 256 dims, 512-token pieces), page of each piece, background reading that waits while she is busy. `doctext.py` extracts text (pages for PDF and slides, Windows' PDF reader + OCR for scanned pages).
  - `tools/desktop.py` (the user's window, never Echo's; capture, OCR, clipboard, Ctrl+C/V) and `tools/files.py` (Windows Search index + walk, like K-Desktop's FileSearch). K-Desktop's whole assistant (the model for Echo's tools) is in git commit fedf695d^ of the K-Desktop repo, not in its current tree.
  - `kdesktop.py`: K-Desktop through its web API (port 2502), paired like one of its devices (`POST /api/pair`; the token is in the vault). Each command and each «call from outside» event becomes a Tool (`kd_*` / `kde_*`, topic `kdesktop`, risk `once`), rebuilt when its event stream says `catalog`. `Toolbox.all()` = built-ins + these. A K-Desktop command that worked lets her claim open/close/volume/media/delete.
  - `vault.py`: secrets in config/secrets.json, each encrypted with DPAPI (this Windows user). Never in config.json, the pages or the prompt.
  - Echo sends `llm.presence_penalty` (0.5) on every request: Llama-Swap's 1.5 for the avatar entry made the model stop mid-answer on code and lists.
  - `llm.py`: the OpenAI-compatible client, with streaming and one-shot calls. `store.py` handles the data/ files, written atomically.
- `app/`: Electron main process. It spawns `uv run python -m echo.server` unless port 8770 is already up, and serves `ui/` through the `echo://` protocol. It also owns the tray, the settings window, and full-screen vs desktop mode. The window follows `config.display` as the screen page receives it (from any page or the tray), so a change made in a browser moves it too.
- `ui/`: plain ES modules with no build step. All visible text goes through `ui/i18n.js` (es and en; `data-i18n*` attributes or `t()`). Never hardcode UI strings, in the tray menu either (`MENU` in main.js). Verify pages with a playwright screenshot (`uvx --with playwright python x.py`, `channel="msedge"`), against http://localhost:8770/. A page that works in a browser must not need `window.shell` (the Electron bridge). `index.html` is the screen, `lipsync.js` holds the Speaker queue and mouth, and `faces/` holds `screenface.js` (face 1) and `orbface.js` (face 2).
  - The faces are WebGL2 fragment shaders (`faces/gl.js`: one full-screen triangle, shared GLSL for signed distances, noise and colour). The motion is worked out in JS (`common.js` FaceState: emotion shapes, blink, gaze, bounce, wake sweep) and passed as uniforms. Glow comes from the distance, not from blur passes: about 0.3 ms a frame at 2.4 MP on the 4070.
  - The canvas is premultiplied, and its alpha is max(brightness, solid coverage), so the desktop mode's transparent window shows her over light backgrounds too.
  - Times sent to a shader are wrapped (`t % 3600`): the shared clock is seconds since 1970, too big for a float.
  - The page draws at most ~60 fps (~30 when she has been asleep for a while), lowers the resolution by itself when frames come late, and changes page styles only when they change. Avoid endless CSS animations and full-screen blend layers: they keep the compositor busy (the app's GPU process went from 58 % to 9 % of a core).
  - For screenshots, `window.__echo` (index.html) has `useFace`, `face` (setState/setEmotion), `fake(on)` (a made-up voice), `say(text, emotion, s)` (a test sentence that is not reported to the core), `msg(m)` (a core message) and `fps()`.
- Not in git: `models/` (libra, parakeet-v3, embeddinggemma), `config/`, `data/` (memory, conversation, activity, vectors), `logs/`, `core/tools/clips/`.
- Roadmap: docs/plan.md. Work phase by phase.

## Conventions
- UI text and commit messages are in Spanish. Code, comments and identifiers are in English.
- The avatar always answers in **English**. The user speaks Spanish or English.
- Listening modes (`mic.mode`): `wake`, `hybrid` or `open`. `called()` in server.py matches her name by sound, either at the start or after a final comma. Her name interrupts her in every mode. `STOP_WORDS` stop her without the LLM.
- Every LLM sentence starts with an emotion tag. `STYLE_FOR_EMOTION` in voice.py maps it to a Libra style.
- `config.save()` stores only the values that differ from `DEFAULTS`. Add new settings to `DEFAULTS`.
- Avatar identity (name, backstory, personality) lives in `cfg["avatar"]`. Speaking rules live in `config.RULES`.

## Testing and hardware: important
- The LLM (Llama-Swap at localhost:8082) is shared with the user's other projects (Radio Slop, Anyone). GPU Swap (port 8095, `GET /estado`) shows who holds the GPU and what is loaded.
  - **Warn before tests that load Bonsai or use a lot of GPU.**
  - Leave Radio Slop running: with GPU Swap, Echo's turns cut its background work and it resumes by itself.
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
RTX 4070 Super 12 GB. At rest Echo uses no GPU: Parakeet, EmbeddingGemma and the aligner run on the CPU; Libra (`Voice.load`/`unload`) and her model load when she is talked to and leave after `llm.keep_minutes` without talking, or when Echo closes. Fixed phrases (yes?, one moment, waking up) are kept in data/voice_cache.pkl so they sound without Libra. Bonsai 2.5 is hybrid (1 attention layer in 4): KV is about 35 KB per token. The shared entry runs at 24k ctx with --parallel 3 (same 24k the user chose on 2026-12-06: 32k overflowed the 12 GB next to Libra and Windows, whose dwm reaches ~1.1 GB by day), measured by GPU Swap at 8.9 GB, 11.4 GB at the peak with Libra. Libra uses about 1.3 GB loaded, 2 GB while speaking.
