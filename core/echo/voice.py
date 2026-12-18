"""The avatar's voice: Libra (nina) -> anime effect, with a viseme track from Parakeet + Paradee.

say(text, style) -> Utterance(pcm float32, sample_rate, visemes, timings)
"""
from __future__ import annotations

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .config import model_dir
from .voicefx import anime

LOG = logging.getLogger("echo")
LIBRA_DIR = model_dir("libra", "Voz/Libra")
PARAKEET_DIR = model_dir("parakeet-v3", "Voz/Parakeet v3")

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


# Libra puts ~0.3 s of silence before a sentence and ~0.4 s after: between two pieces of one answer that was
# ~0.8 s, a comma sounding like a full stop (the «not fluid» speech). Each piece keeps only a little of it, and
# the pause after it comes from its last punctuation instead (pause_ms, used by the screen).
KEEP_LEAD, KEEP_TAIL, FADE = 0.03, 0.06, 0.012
PAUSES = ((r"\.\.\.$|…$", 500), (r"[?!][\"')\]]*$", 420), (r"\.[\"')\]]*$", 380), (r"[,;:—–-]$", 160))


# how a word must sound in a language whose rules read it wrong: her name «Echo» read with Spanish rules is «hecho»
# (/ˈe.tʃo/); she says «Eco». Only what Libra reads changes: the subtitles and the conversation keep «Echo». The verb
# («te echo de menos», «lo echo») is lower case or followed by «de menos», and stays.
SAY_AS = {"es": [(re.compile(r"\bEcho\b(?! de menos)"), "Eco"), (re.compile(r"\bECHO\b"), "ECO")]}


def spoken(text: str, lang: str) -> str:
    for pat, sub in SAY_AS.get(lang, []):
        text = pat.sub(sub, text)
    return text


def pause_after(text: str) -> int:
    """How long to wait after a piece, from how it ends (ms)."""
    t = text.strip()
    for rx, ms in PAUSES:
        if re.search(rx, t):
            return ms
    return 200


def trim(pcm: np.ndarray, sr: int, db: float = -42) -> tuple[np.ndarray, float]:
    """Cuts the silence at both ends (keeping a little, with short fades). Returns (pcm, seconds cut at the start)."""
    hop = max(1, sr // 100)
    n = len(pcm) // hop
    if n < 3:
        return pcm, 0.0
    env = np.sqrt(np.mean(pcm[: n * hop].reshape(n, hop) ** 2, axis=1))
    on = np.nonzero(env > env.max() * 10 ** (db / 20))[0]
    if not len(on):
        return pcm, 0.0
    a = max(0, on[0] * hop - int(KEEP_LEAD * sr))
    b = min(len(pcm), (on[-1] + 1) * hop + int(KEEP_TAIL * sr))
    out = pcm[a:b].astype(np.float32, copy=True)
    f = min(int(FADE * sr), len(out) // 4)
    if f > 0:
        ramp = np.linspace(0, 1, f, dtype=np.float32)
        if a > 0:
            out[:f] *= ramp
        if b < len(pcm):
            out[-f:] *= ramp[::-1]
    return out, a / sr


class Voice:
    def __init__(self, voice: str = "nina", pitch: float = 1.35, formant: float = 1.12, effect: bool = True,
                 language: str = "en", pace: str = "normal"):
        import onnx_asr
        from .align import Aligner
        from .tts import TTS

        self.voice, self.pitch, self.formant, self.effect = voice, pitch, formant, effect
        self.language, self.pace = language, pace
        self.fast_align = True
        # Libra (the only part on the GPU, ~1.9 GB) loads when she has something to say and is freed after a while
        # without talking (load / unload, called on the TTS thread). Parakeet, the aligner and the rest run on the CPU.
        self.libra = None
        self.on_change = None   # called with True / False when Libra loads or leaves the GPU (tells GPU Swap)
        self.sample_rate = json.loads((LIBRA_DIR / "config.json").read_text(encoding="utf-8"))["sample_rate"]
        asr = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", str(PARAKEET_DIR), quantization="int8")
        self.asr = asr
        self.aligner = Aligner(asr.with_timestamps(), TTS(voice="af_heart", threads=2))
        self._pool = ThreadPoolExecutor(2)
        try:                                        # warm-up of the CPU parts (misaki, ONNX sessions), no GPU
            self.aligner.visemes_fast(np.zeros(self.sample_rate, np.float32), self.sample_rate, "Hi there.", "en")
        except Exception as e:
            LOG.info("voice: aligner warm-up: %s", e)

    @property
    def loaded(self) -> bool:
        return self.libra is not None

    def load(self):
        """Libra onto the GPU, warmed up (CUDA graphs): a few seconds, while her model loads too."""
        if self.libra is not None:
            return
        from libra_tts import LibraTTS
        t0 = time.perf_counter()
        self.libra = LibraTTS(str(LIBRA_DIR))
        self.libra.synthesize("Hi there.", voice=self.voice, lang="en", style="cheerful")
        LOG.info("voice: Libra loaded in %d ms", 1000 * (time.perf_counter() - t0))
        if self.on_change:
            self.on_change(True)

    def unload(self):
        """Frees the GPU from Libra."""
        if self.libra is None:
            return
        import gc

        import torch
        self.libra = None
        gc.collect()
        torch.cuda.empty_cache()
        LOG.info("voice: Libra unloaded")
        if self.on_change:
            self.on_change(False)

    def configure(self, v: dict):
        """The active voice from the config (voice.*): Libra speaker, language, pace and the anime effect."""
        self.voice, self.language = v["name"], v.get("language", "en")
        self.pace, self.effect = v.get("pace", "normal"), v["effect"]
        self.pitch, self.formant = v["pitch"], v["formant"]

    @property
    def languages(self) -> dict:
        langs = json.loads((LIBRA_DIR / "config.json").read_text(encoding="utf-8")).get("languages", {})
        return {k: v["name"] for k, v in langs.items()}

    def say(self, text: str, style: str | None = "cheerful", seed: int = 0) -> Utterance:
        self.load()
        t0 = time.perf_counter()
        pace = self.pace if self.pace in ("slow", "fast") else None
        lang = written_in(text, self.language)      # a Spanish sentence is never read with English rules, nor the reverse
        said = spoken(text, lang)                   # «Echo» in Spanish: «Eco», not «hecho»
        raw = self.libra.synthesize(said, voice=self.voice, lang=lang, style=style, pace=pace, seed=seed)
        t1 = time.perf_counter()
        sr = self.sample_rate
        # effect and alignment in parallel (both CPU; alignment listens to the clean voice)
        fx = self._pool.submit(anime, raw, sr, self.pitch, self.formant) if self.effect else None
        words = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", said)).strip()      # <laugh> is sound, not words
        al = (self._pool.submit(self.aligner.visemes_fast, raw, sr, words, lang) if self.fast_align or lang != "en"
              else self._pool.submit(self.aligner.visemes, raw, sr, words))
        phonemes, visemes, heard = al.result()
        pcm = fx.result() if fx else raw
        pcm, cut = trim(pcm, sr)
        if cut:                                     # the mouth moves with the sound: same shift
            ms = cut * 1000
            visemes = [{**v, "start_ms": max(0.0, v["start_ms"] - ms), "end_ms": max(0.0, v["end_ms"] - ms)}
                       for v in visemes if v["end_ms"] > ms]
            phonemes = [(p, max(0.0, s - ms), max(0.0, e - ms)) for p, s, e in phonemes if e > ms]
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
