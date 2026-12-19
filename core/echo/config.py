"""Settings, shared by the core and the app (the app edits them through the WebSocket)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
KLAB = ROOT.parents[1]        # K-Lab's folder: Echo lives in Texto\Echo, next to the engines and everyone's models


def model_dir(name: str, shared: str) -> Path:
    """Where a model is: in her own models/ if it is there, else with K-Lab's (K-Lab/Modelos)."""
    own = ROOT / "models" / name
    return own if own.exists() or not (KLAB / "Modelos").is_dir() else KLAB / "Modelos" / shared

CONFIG_FILE = CONFIG_DIR / "config.json"

# The avatar: who she is. Editable in the settings; later there can be several.
DEFAULT_AVATAR = {
    "name": "Echo",
    "backstory": "You live on the user's computer, as a face of light on their screen. "
                 "You can hear them and talk back; you like keeping them company while they work or play.",
    "personality": "Lively, warm and a little cheeky. Curious, playful, quick with a joke, "
                   "but caring and honest when it matters.",
}

# What the model reads (rules, tool instructions, context) is in prompts.py, in the language of her voice.
from .prompts import LANGUAGES, system_prompt, tool_prompt  # noqa: E402,F401  (kept here: other modules import them from config)


DEFAULTS = {
    "llm": {
        "url": "http://localhost:8082/v1",
        # Qwen4 35B A3B on Strata (since 2026-12-09), shared with Radio Slop and Anyone through Llama-Swap; Strata answers
        # one request at a time and GPU Swap decides who uses the GPU
        "model": "strata-qwen4-35b-a3b-shared:nothink",
        "temperature": 0.8,
        # the server's own is 1.5 (Llama-Swap): it made her stop mid-answer whenever words had to repeat (code,
        # lists of numbers). Her repetition guard (turn.py) handles repeating a whole answer.
        "presence_penalty": 0.5,
        "max_tokens": 2000,
        "history_turns": 20,
        "new_topic_hours": 6,
        "unload_on_exit": True,    # closing Echo frees her model from the GPU (only hers)
        "keep_minutes": 30,        # her model and her voice stay loaded this long after the last turn, then leave the GPU (0: the server decides)
        "start_command": str(KLAB / "Motores" / "Llama-Swap" / "Llama-Swap.vbs"),
    },
    "avatar": DEFAULT_AVATAR,
    # the active voice; «preset» is the saved voice it came from (see «voices»)
    "voice": {"preset": "echo", "language": "en", "name": "nina", "effect": True, "pitch": 1.35, "formant": 1.12, "pace": "normal",
              "volume": 1.0},          # volume: of her voice, on the screen that plays it (the HUD's speaker)
    "voices": [
        {"id": "echo", "label": "Echo", "language": "en", "name": "nina", "effect": True, "pitch": 1.35, "formant": 1.12, "pace": "normal"},
        {"id": "echo-es", "label": "Echo en español", "language": "es", "name": "nina", "effect": True, "pitch": 1.35, "formant": 1.12, "pace": "normal"},
    ],
    "ui": {"language": "es"},
    # Ajustes › General: how the program behaves (the Electron app reads these)
    "app": {"autostart": False, "start_hidden": False, "show_on_speak": True, "close_to_tray": True,
            "hotkey_toggle": "Ctrl+Alt+E", "hotkey_talk": "Ctrl+Alt+Space"},
    "mic": {
        "device": None,            # Windows endpoint id; None = the default communications microphone
        "capture": "windows",      # windows: Windows' own echo canceller (falls back to Echo's own if not offered) | echo
        "enabled": True,
        "muted": False,            # the mute button: kept across restarts
        "mode": "hybrid",          # wake (only her name) | hybrid (name, then a few seconds of conversation) | open
        "follow_up_s": 8,          # hybrid: how long she keeps listening after answering
        "vad_threshold": 0.5,
        "min_silence_ms": 600,     # pause that ends your turn
        "min_speech_ms": 250,
        "barge_in": "name",        # cutting her off while she talks: name (her name or «para») | smart (any words, PC mic) | off
        "duck": True,              # turn other programs down while she listens and talks
        "duck_level": 0.15,
    },
    "memory": {"enabled": True, "learn": True, "recall": 4},
    # «Lo que sabe» (knowledge.py): the user's folders, indexed by meaning so she can search them
    "knowledge": {"folders": [], "excluded": [], "ocr": True, "speed": "normal", "paused": False},
    # disabled: tools turned off; risk: «when it asks» per tool (safe | once | always); approved: «yes, don't ask again»
    "tools": {"enabled": True, "location": "", "disabled": [], "risk": {}, "approved": []},
    "display": {"face": "screen", "mode": "screen", "monitor": 1, "desktop_size": 520},
    # K-Desktop through its web API (kdesktop.py); the token is a secret (vault.py). hidden: its hidden commands too
    "kdesktop": {"enabled": True, "url": "http://localhost:2502", "hidden": False, "ask": False},
    # K-Lab's GPU turns (gpu.py; it was GPU Swap): turns on the GPU shared with Radio Slop and Anyone. Not running: as before
    "gpuswap": {"url": "http://127.0.0.1:8095"},
    # MCP servers (tools/mcp.py): [{name, command, args, env, url, enabled}]; started when used, stopped when idle
    "mcp": {"servers": []},
    # the browser (web.py): always from this PC; lan lets the other devices of the local network in (no key)
    "web": {"lan": False, "proxy": False, "proxy_from": "10.0.0.1"},     # proxy_from: its addresses, comma separated
}


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def load() -> dict:
    try:
        return _merge(DEFAULTS, json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULTS)


def _diff(cfg, base):
    """Only what differs from the defaults, so changing a default later reaches existing installs."""
    out = {}
    for k, v in cfg.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            d = _diff(v, base[k])
            if d:
                out[k] = d
        elif k not in base or base[k] != v:
            out[k] = v
    return out


def save(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(_diff(cfg, DEFAULTS), indent=2, ensure_ascii=False), encoding="utf-8")


def update(cfg: dict, patch: dict) -> dict:
    new = _merge(cfg, patch)
    save(new)
    return new
