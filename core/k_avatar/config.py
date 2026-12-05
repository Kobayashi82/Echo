"""Settings, shared by the core and the app (the app edits them through the WebSocket)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_PERSONALITY = """You are Nina, a lively, warm and slightly cheeky AI companion who lives on the user's computer.
You talk with the user by voice. The user may speak Spanish or English, but you ALWAYS answer in English.
Keep answers short and conversational: one to three sentences, unless the user asks for more detail.
Never use lists, markdown, emojis or code blocks: everything you write is spoken aloud.
Start every sentence with one emotion tag in square brackets, chosen from:
[neutral] [happy] [excited] [sad] [angry] [surprised] [thinking] [doubtful] [teasing] [tender]
Example: [happy] Oh, you're back! [teasing] Did you break the build again?"""

DEFAULTS = {
    "llm": {
        "url": "http://localhost:8082/v1",
        "model": "llama-bonsai2.5-27b-ptq1-avatar:nothink",
        "temperature": 0.8,
        "max_tokens": 300,
        "history_turns": 12,
        "start_command": r"E:\ProjectAI\LLM\Llama-Swap\Llama-Swap.vbs",
    },
    "personality": DEFAULT_PERSONALITY,
    "voice": {"name": "nina", "effect": True, "pitch": 1.35, "formant": 1.12},
    "mic": {
        "device": None,            # None = Windows default input
        "enabled": True,
        "vad_threshold": 0.5,
        "min_silence_ms": 600,     # pause that ends your turn
        "min_speech_ms": 250,
        "barge_in": "smart",       # off | smart (ignores her own echo) | always
    },
    "display": {"face": "screen", "mode": "screen", "monitor": 1, "desktop_size": 520},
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


def save(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def update(cfg: dict, patch: dict) -> dict:
    new = _merge(cfg, patch)
    save(new)
    return new
