"""The avatar's voice: Libra (nina) -> anime effect, with a viseme track from Parakeet + Paradee.

say(text, style) -> Utterance(pcm float32, sample_rate, visemes, timings)
"""
from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .voicefx import anime

ROOT = Path(__file__).resolve().parents[2]
LIBRA_DIR = ROOT / "models" / "libra"
PARAKEET_DIR = ROOT / "models" / "parakeet-v3"

# emotion tag from the LLM -> Libra style
STYLE_FOR_EMOTION = {
    "neutral": "cheerful", "happy": "cheerful", "amused": "cheerful", "excited": "excited",
    "sad": "sad", "angry": "serious", "surprised": "excited", "thinking": "calm",
    "doubtful": "wry", "teasing": "wry", "tender": "tender", "scared": "frightened",
}


_ES = set("que de el la los las es en y por para con una un ya he tu te lo le se mi no si muy pero como esta este estoy eres "
           "hay ahora tengo puedo quieres vale hola bueno porque donde cuando gracias".split())
_EN = set("the you is are and to of it i that your have with this what for be was can do my me not on so just it's i'm "
          "you're don't here there now how hi okay well really".split())


def written_in(text: str, default: str) -> str:
    """Spanish or English, by its words (Libra reads Latin script as English unless told): only between those two."""
    if default not in ("en", "es", "?"):        # "?": just tell which of the two, if clear
        return default
    t = text.lower()
    words = re.findall(r"[a-záéíóúñü']+", t)
    es = sum(w in _ES for w in words) + 2 * len(re.findall(r"[ñáéíóú¿¡]", t))
    en = sum(w in _EN for w in words)
    if es > en and es >= 2:
        return "es"
    if en > es and en >= 2:
        return "en"
    return default


@dataclass
class Utterance:
    pcm: np.ndarray
    sample_rate: int
    visemes: list
    phonemes: list
    text: str
    heard: str = ""
    timings: dict = field(default_factory=dict)


class Voice:
    def __init__(self, voice: str = "nina", pitch: float = 1.35, formant: float = 1.12, effect: bool = True,
                 language: str = "en", pace: str = "normal"):
        import onnx_asr
        from libra_tts import LibraTTS

        from .align import Aligner
        from .tts import TTS

        self.voice, self.pitch, self.formant, self.effect = voice, pitch, formant, effect
        self.language, self.pace = language, pace
        self.fast_align = True
        self.libra = LibraTTS(str(LIBRA_DIR))
        self.sample_rate = self.libra.sample_rate
        asr = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", str(PARAKEET_DIR), quantization="int8")
        self.asr = asr
        self.aligner = Aligner(asr.with_timestamps(), TTS(voice="af_heart", threads=2))
        self._pool = ThreadPoolExecutor(2)
        self.say("Hi there.", "cheerful")  # warm-up: CUDA graphs, misaki, ONNX sessions

    def configure(self, v: dict):
        """The active voice from the config (voice.*): Libra speaker, language, pace and the anime effect."""
        self.voice, self.language = v["name"], v.get("language", "en")
        self.pace, self.effect = v.get("pace", "normal"), v["effect"]
        self.pitch, self.formant = v["pitch"], v["formant"]

    @property
    def languages(self) -> dict:
        return {k: v["name"] for k, v in self.libra.cfg.languages.items()}

    def say(self, text: str, style: str | None = "cheerful", seed: int = 0) -> Utterance:
        t0 = time.perf_counter()
        pace = self.pace if self.pace in ("slow", "fast") else None
        lang = written_in(text, self.language)      # a Spanish sentence is never read with English rules, nor the reverse
        raw = self.libra.synthesize(text, voice=self.voice, lang=lang, style=style, pace=pace, seed=seed)
        t1 = time.perf_counter()
        sr = self.sample_rate
        # effect and alignment in parallel (both CPU; alignment listens to the clean voice)
        fx = self._pool.submit(anime, raw, sr, self.pitch, self.formant) if self.effect else None
        words = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", text)).strip()      # <laugh> is sound, not words
        al = (self._pool.submit(self.aligner.visemes_fast, raw, sr, words, lang) if self.fast_align or lang != "en"
              else self._pool.submit(self.aligner.visemes, raw, sr, words))
        phonemes, visemes, heard = al.result()
        pcm = fx.result() if fx else raw
        t2 = time.perf_counter()
        return Utterance(pcm, sr, visemes, phonemes, text, heard,
                         {"tts_ms": round(1000 * (t1 - t0)), "post_ms": round(1000 * (t2 - t1)),
                          "audio_ms": round(1000 * len(pcm) / sr)})


if __name__ == "__main__":
    import json
    import sys

    import soundfile as sf

    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "tools" / "clips"
    out.mkdir(parents=True, exist_ok=True)
    lines = [
        ("Oh! You're back! I missed you... well, kind of.", "cheerful"),
        ("So, what are we breaking today? Please tell me it's not the build again.", "wry"),
        ("Hmm, let me think about that for a moment.", "calm"),
        ("Wait, really? That's amazing! We should totally try it right now!", "excited"),
    ]
    t0 = time.perf_counter()
    v = Voice()
    print(f"load {time.perf_counter() - t0:.1f}s")
    clips = []
    for i, (line, style) in enumerate(lines):
        u = v.say(line, style)
        name = f"nina{i + 1}"
        sf.write(out / f"{name}.wav", u.pcm, u.sample_rate)
        clips.append({"id": name, "text": line, "style": style, "audio": f"{name}.wav", "sample_rate": u.sample_rate,
                      "duration_ms": u.timings["audio_ms"], "phonemes": u.phonemes, "visemes": u.visemes})
        print(name, style, u.timings, "| heard:", u.heard)
    (out / "clips.json").write_text(json.dumps(clips, ensure_ascii=False, indent=1), encoding="utf-8")
