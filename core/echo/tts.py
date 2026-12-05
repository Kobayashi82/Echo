"""Paradee TTS with per-phoneme timings and a viseme track.

synthesize(text) -> (pcm float32, sample_rate, phonemes, visemes)
  phonemes: [(phoneme, start_ms, end_ms)]
  visemes:  [{"v": "aa"|"ih"|"ou"|"ee"|"oh"|"mm"|"sil", "start_ms", "end_ms", "weight"}]
"""
from __future__ import annotations

import time

import numpy as np
from paradee import Paradee, SAMPLE_RATE

FRAME_SAMPLES = 600  # Paradee duration unit: one frame = 600 samples at 24 kHz = 25 ms
FRAME_MS = FRAME_SAMPLES * 1000 / SAMPLE_RATE

# misaki (American English) phoneme -> list of (viseme, weight). Diphthongs get two halves.
_V = {
    # vowels
    "æ": [("aa", 0.8), ], "ɑ": [("aa", 1.0)], "a": [("aa", 1.0)], "ʌ": [("aa", 0.75)],
    "ə": [("aa", 0.45)], "ᵊ": [("aa", 0.3)], "ɐ": [("aa", 0.5)],
    "ɛ": [("ee", 0.8)], "e": [("ee", 0.8)],
    "ɪ": [("ih", 0.7)], "i": [("ih", 0.9)],
    "ʊ": [("ou", 0.7)], "u": [("ou", 0.9)],
    "ɔ": [("oh", 0.9)], "o": [("oh", 0.9)],
    "ɜ": [("oh", 0.5)], "ɚ": [("oh", 0.45)],
    "A": [("ee", 0.8), ("ih", 0.6)],   # eɪ
    "I": [("aa", 1.0), ("ih", 0.6)],   # aɪ
    "W": [("aa", 0.9), ("ou", 0.7)],   # aʊ
    "O": [("oh", 0.9), ("ou", 0.7)],   # oʊ
    "Y": [("oh", 0.9), ("ih", 0.6)],   # ɔɪ
    # consonants
    "p": [("mm", 1.0)], "b": [("mm", 1.0)], "m": [("mm", 1.0)],
    "f": [("ih", 0.25)], "v": [("ih", 0.25)],
    "w": [("ou", 0.6)], "ɹ": [("ou", 0.35)],
    "ʃ": [("ou", 0.4)], "ʒ": [("ou", 0.4)], "ʧ": [("ou", 0.4)], "ʤ": [("ou", 0.4)],
    "θ": [("ih", 0.3)], "ð": [("ih", 0.3)],
    "s": [("ih", 0.3)], "z": [("ih", 0.3)], "t": [("ih", 0.25)], "d": [("ih", 0.25)],
    "n": [("ih", 0.2)], "l": [("aa", 0.25)], "ɾ": [("aa", 0.25)], "j": [("ih", 0.4)],
    "k": [("aa", 0.2)], "ɡ": [("aa", 0.2)], "g": [("aa", 0.2)], "ŋ": [("aa", 0.15)],
    "h": [("aa", 0.3)], "ʔ": [("sil", 0.0)],
}
_SILENT = set(" .,!?;:—…\"'()-")


F0_TENSOR = "/F0_proj/Conv_output_0"  # predicted pitch curve (Hz), feeds both the decoder and the harmonic head


def _patched_model(path: str) -> bytes:
    """Paradee graph with two changes: a `pitch` input that scales the predicted F0 curve
    (a natural pitch shift: the harmonics are generated from it), and the per-token durations as an output."""
    import onnx
    from onnx import TensorProto, helper

    m = onnx.load(path)
    g = m.graph
    g.input.append(helper.make_tensor_value_info("pitch", TensorProto.FLOAT, [1]))
    scaled = F0_TENSOR + "_scaled"
    for n in g.node:
        for i, name in enumerate(n.input):
            if name == F0_TENSOR:
                n.input[i] = scaled
    idx = next(i for i, n in enumerate(g.node) if F0_TENSOR in n.output)
    g.node.insert(idx + 1, helper.make_node("Mul", [F0_TENSOR, "pitch"], [scaled], name="/pitch_shift"))
    g.output.append(helper.make_tensor_value_info("/Clip_output_0", TensorProto.FLOAT, None))
    return m.SerializeToString()


class TTS:
    def __init__(self, voice: str = "af_heart", speed: float = 1.0, pitch: float = 1.0, threads: int = 2):
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download

        self.voice, self.speed, self.pitch = voice, speed, pitch
        self.model = Paradee(threads=threads)
        self.model.check_voice(voice)
        so = ort.SessionOptions()
        so.intra_op_num_threads, so.inter_op_num_threads = threads, 1
        path = hf_hub_download("sahilmahendrakar/Paradee-8M-v1.3", "onnx/paradee_int8.onnx", revision="v1.3")
        self.session = ort.InferenceSession(_patched_model(path), so, providers=["CPUExecutionProvider"])
        self.sample_rate = SAMPLE_RATE
        self.synthesize("Hi.")  # warm up misaki / spacy so the first real sentence is fast

    def _run(self, phonemes):
        m = self.model
        ids = [0] + [m.vocab[c] for c in phonemes if c in m.vocab][:510] + [0]
        feed = {"input_ids": np.array([ids], np.int64), "speed": np.array([self.speed], np.float32),
                "voice": np.array([m.voices.index(self.voice)], np.int64), "pitch": np.array([self.pitch], np.float32)}
        wav, dur = self.session.run(None, feed)
        return wav[0], np.rint(dur.reshape(-1)).astype(np.int64)

    def synthesize(self, text: str):
        m = self.model
        parts, phonemes, offset_ms = [], [], 0.0
        for chunk in m._chunks(text, self.voice):
            audio, frames = self._run(chunk)
            chars = [c for c in chunk if c in m.vocab][: len(frames) - 2]
            t = offset_ms + frames[0] * FRAME_MS  # skip leading pad
            for c, f in zip(chars, frames[1:]):
                d = float(f) * FRAME_MS
                if d > 0:
                    phonemes.append((c, round(t, 1), round(t + d, 1)))
                t += d
            offset_ms += len(audio) * 1000 / SAMPLE_RATE
            parts.append(audio)
        pcm = np.concatenate(parts) if parts else np.zeros(0, np.float32)
        return pcm, SAMPLE_RATE, phonemes, to_visemes(phonemes)


def to_visemes(phonemes):
    out = []
    for p, s, e in phonemes:
        if p in "ˈˌː":
            continue
        if p in _SILENT:
            v = [("sil", 0.0)]
        else:
            v = _V.get(p, [("aa", 0.3)])
        step = (e - s) / len(v)
        for i, (name, w) in enumerate(v):
            out.append({"v": name, "start_ms": round(s + i * step, 1), "end_ms": round(s + (i + 1) * step, 1), "weight": w})
    # merge consecutive silences
    merged = []
    for x in out:
        if merged and x["v"] == "sil" and merged[-1]["v"] == "sil":
            merged[-1]["end_ms"] = x["end_ms"]
        else:
            merged.append(x)
    return merged


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    import soundfile as sf

    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("out")
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "Hi! I'm your little desktop companion. Maybe we could build something beautiful together, piece by piece.",
        "Hmm, that's a good question. Let me think about it for a moment... Okay, I've got it!",
        "Wow, really? Oh no, please tell me you didn't break the build again.",
    ]
    t0 = time.perf_counter()
    tts = TTS()
    print(f"load {1000 * (time.perf_counter() - t0):.0f} ms")
    clips = []
    for i, line in enumerate(lines):
        t0 = time.perf_counter()
        pcm, sr, ph, vis = tts.synthesize(line)
        ms = 1000 * (time.perf_counter() - t0)
        dur = len(pcm) / sr
        name = f"line{i + 1}"
        sf.write(out_dir / f"{name}.wav", pcm, sr)
        clips.append({"id": name, "text": line, "audio": f"{name}.wav", "sample_rate": sr,
                      "duration_ms": round(dur * 1000), "phonemes": ph, "visemes": vis})
        print(f"{name}: {dur:.2f}s audio in {ms:.0f} ms ({dur * 1000 / ms:.0f}x)  phonemes={len(ph)}  last_end={ph[-1][2] if ph else 0:.0f}ms")
    (out_dir / "clips.json").write_text(json.dumps(clips, ensure_ascii=False, indent=1), encoding="utf-8")
