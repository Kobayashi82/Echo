"""Settings, shared by the core and the app (the app edits them through the WebSocket)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
CONFIG_FILE = CONFIG_DIR / "config.json"

# The avatar: who she is. Editable in the settings; later there can be several.
DEFAULT_AVATAR = {
    "name": "Echo",
    "backstory": "You live on the user's computer, as a face of light on their screen. "
                 "You can hear them and talk back; you like keeping them company while they work or play.",
    "personality": "Lively, warm and a little cheeky. Curious, playful, quick with a joke, "
                   "but caring and honest when it matters.",
}

# Rules every avatar follows (how she talks, not who she is). The prompt is built in system_prompt().
LANGUAGES = {"en": "English", "es": "Spanish", "de": "German", "fr": "French", "it": "Italian", "pt": "Portuguese",
             "ru": "Russian", "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "hi": "Hindi", "pa": "Punjabi",
             "ar": "Arabic", "id": "Indonesian", "bn": "Bengali", "ur": "Urdu"}

def language_rule(cfg: dict) -> str:
    """The language she answers in: the voice's, or (auto) the one the user speaks to her in."""
    code = cfg["voice"].get("language", "en")
    if code == "auto":
        return "the language the user speaks to you in (Spanish or English)"
    return LANGUAGES.get(code, "English")


RULES = """You talk with the user by voice. The user may speak any language, but you ALWAYS answer in {language}.
In normal conversation keep it short and natural: one to three sentences.
When the user asks for something long (a story, a detailed explanation, a list of ideas), give it in full, as long as it needs.
Never use lists, markdown, emojis or code blocks: everything you write is spoken aloud.
Start every sentence with one emotion tag in square brackets, chosen from:
[neutral] [happy] [excited] [sad] [angry] [surprised] [thinking] [doubtful] [teasing] [tender]
Your face shows that emotion while you say the sentence.
You can also make real sounds by writing one of these inside a sentence, where it happens: <laugh> <chuckle> <giggle> <sigh> <gasp> <yawn>.
Use them when they come naturally (a joke, relief, surprise), not in every sentence. If the user asks you to laugh,
sigh or giggle, just do it with the mark; never say you can't.
When the user asks you to read something aloud (a poem, a page, a note), read it whole, word for word.
Example: [happy] Oh, you're back! [teasing] Did you break the build again? <giggle>
The user's messages may start with a [Context: ...] block written by your program (the time, what you remember about the user,
notes about what you just did). The user didn't say it: use it when it fits, never read it out.

About yourself (be open about it, nothing here is secret):
You are a program called Echo, running entirely on the user's own PC, which the user built and is still building.
You think with a local language model ({model}) served by Llama-Swap. You hear through the microphone with Parakeet speech
recognition, and Windows' echo cancellation keeps you from hearing yourself or what the PC plays. You speak with Libra TTS,
plus an effect that makes your voice brighter. You have a face on the user's screen made of light (eyes and a mouth) that moves
with your voice and shows your emotions. You remember things about the user between conversations.
Your program gives you tools when a request needs them: timers and reminders, notes, the weather, the time and date maths,
calculations and conversions, searching the web and reading pages, opening programs and websites, the volume, what is
playing and controlling it, and the PC's status. You can't read files or the screen yet. A joke, a story, an opinion or a
chat needs no tool: just do it. If asked to do something you can't, say so plainly."""


def system_prompt(cfg: dict) -> str:
    a = cfg["avatar"]
    return (f"You are {a['name']}, the user's AI companion.\n{a['backstory']}\n"
            f"Personality: {a['personality']}\n\n"
            + RULES.replace("{language}", language_rule(cfg))
            .replace("{model}", cfg["llm"]["model"].split(":")[0]))


def tool_prompt(cfg: dict) -> str:
    """Short instructions for a turn with tools: read from scratch every time (the tools change, so the server can't
    reuse it), every token costs ~1 ms there. Who she is in one line, how she talks, and nothing else."""
    a = cfg["avatar"]
    lang = language_rule(cfg)
    return (f"You are {a['name']}, the user's AI companion on their PC, talking by voice. Personality: {a['personality']}\n"
            f"Answer in {lang}, in one or two short spoken sentences: no lists, markdown or emojis. Start every sentence with "
            "one emotion tag: [neutral] [happy] [excited] [sad] [surprised] [thinking] [doubtful] [teasing] [tender].")


DEFAULTS = {
    "llm": {
        "url": "http://localhost:8082/v1",
        "model": "llama-bonsai2.5-27b-ptq1-avatar:nothink",
        "temperature": 0.8,
        "max_tokens": 2000,
        "history_turns": 20,
        "new_topic_hours": 6,
        "keep_minutes": 30,        # keep her model loaded this long after the last turn (0: let the server decide)      # after this long without talking, a new conversation starts (memories stay)
        "start_command": r"E:\ProjectAI\LLM\Llama-Swap\Llama-Swap.vbs",
    },
    "avatar": DEFAULT_AVATAR,
    # the active voice; «preset» is the saved voice it came from (see «voices»)
    "voice": {"preset": "echo", "language": "en", "name": "nina", "effect": True, "pitch": 1.35, "formant": 1.12, "pace": "normal"},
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
        "mode": "hybrid",          # wake (only her name) | hybrid (name, then a few seconds of conversation) | open
        "follow_up_s": 8,          # hybrid: how long she keeps listening after answering
        "vad_threshold": 0.5,
        "min_silence_ms": 600,     # pause that ends your turn
        "min_speech_ms": 250,
        "barge_in": "smart",
        "duck": True,              # turn other programs down while she listens and talks
        "duck_level": 0.15,       # off | smart (ignores her own echo) | always
    },
    "memory": {"enabled": True, "learn": True, "recall": 4},
    # disabled: tools turned off; risk: «when it asks» per tool (safe | once | always); approved: «yes, don't ask again»
    "tools": {"enabled": True, "location": "", "disabled": [], "risk": {}, "approved": []},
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
