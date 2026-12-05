"""Viseme track for audio that comes without phoneme timings (Libra).

1. Parakeet gives the start time of every word it hears (80 ms resolution).
2. Each word's real span is trimmed to where there is sound (energy envelope).
3. Inside the span, the word's phonemes (misaki G2P, as Paradee uses) are laid out with the durations
   Paradee's duration predictor gives them, scaled to fit.
"""
from __future__ import annotations

import re

import numpy as np

from .tts import FRAME_MS, to_visemes

_ALNUM = re.compile(r"[a-z0-9']+")


def _norm(w: str) -> str:
    return "".join(_ALNUM.findall(w.lower().replace("’", "'")))


def parakeet_words(result):
    """Join Parakeet tokens into words: [(word, start_s)]. Punctuation tokens become pause markers."""
    words = []
    for tok, t in zip(result.tokens, result.timestamps):
        if tok.startswith(" ") or not words:
            text = tok.strip()
            if text and _norm(text):
                words.append([text, float(t)])
            elif text:  # punctuation alone
                words.append([text, float(t)])
        else:
            words[-1][0] += tok
    return [(w, t) for w, t in words]


class Aligner:
    def __init__(self, asr_ts, paradee_tts):
        self.asr = asr_ts            # onnx_asr model .with_timestamps()
        self.ptts = paradee_tts      # k_avatar.tts.TTS (for G2P + duration predictor)

    def _word_phonemes(self, text: str):
        """[(word, [(phoneme, rel_duration)])] from misaki + Paradee durations."""
        g2p = self.ptts.model.g2p(self.ptts.voice)
        _, tokens = g2p(text)
        words = []
        for tk in tokens or []:
            ph = "".join(c for c in (tk.phonemes or "") if c in self.ptts.model.vocab)
            if ph and _norm(tk.text):
                words.append((tk.text, ph))
        if not words:
            return []
        # one Paradee run over the whole sentence (words joined by spaces), then split per word
        joined = " ".join(ph for _, ph in words)[:500]
        _, frames = self.ptts._run(joined)
        frames = frames[1:-1].astype(float)
        out, i = [], 0
        for text, ph in words:
            d = frames[i:i + len(ph)]
            d = np.pad(d, (0, len(ph) - len(d)), constant_values=1.0)
            out.append((text, list(zip(ph, np.where(d <= 0, 0.5, d)))))
            i += len(ph) + 1  # skip the space
        return out

    def visemes(self, pcm: np.ndarray, sr: int, text: str | None = None):
        res = self.asr.recognize(pcm, sample_rate=sr)
        heard = [(w, t) for w, t in parakeet_words(res)]
        dur_s = len(pcm) / sr
        # energy envelope at 10 ms
        hop = int(sr * 0.01)
        n = len(pcm) // hop
        rms = np.sqrt(np.mean(pcm[: n * hop].reshape(n, hop) ** 2, axis=1)) if n else np.zeros(1)
        thr = 0.06 * (rms.max() + 1e-9)
        loud = rms > thr

        # word spans: from its start to the next token start (punctuation counts as a boundary)
        spans = []
        for i, (w, t) in enumerate(heard):
            if not _norm(w):
                continue
            end = heard[i + 1][1] if i + 1 < len(heard) else dur_s
            # Parakeet stamps lag ~100 ms (measured against the energy envelope): shift, then snap onto sound
            a, b = int((t - 0.10) / 0.01), min(n, int((end - 0.10) / 0.01) + 1)
            a = max(0, a - 3)
            idx = np.nonzero(loud[a:b])[0]
            if len(idx) == 0:
                continue
            spans.append((w, (a + idx[0]) * 0.01, (a + idx[-1] + 1) * 0.01))

        # phonemes of what was heard (fall back to the source text if recognition is empty)
        wp = self._word_phonemes(" ".join(w for w, _, _ in spans) if spans else (text or ""))
        phonemes = []
        j = 0
        for w, s, e in spans:
            # match the next G2P word with the same normalized text (tolerate small mismatches)
            k = j
            while k < len(wp) and _norm(wp[k][0]) != _norm(w):
                k += 1
            if k == len(wp):
                k = j if j < len(wp) else None
            if k is None:
                continue
            j = k + 1
            ph = wp[k][1]
            total = sum(d for _, d in ph)
            t = s
            for p, d in ph:
                dd = (e - s) * d / total
                phonemes.append((p, round(t * 1000, 1), round((t + dd) * 1000, 1)))
                t += dd
        return phonemes, to_visemes(phonemes), res.text


    def visemes_fast(self, pcm: np.ndarray, sr: int, text: str):
        """Vowel shapes only (the app takes how open the mouth is from the audio itself): the text's phonemes with
        Paradee's relative durations, spread over the part of the audio that has sound. ~20 ms, no recognition."""
        hop = int(sr * 0.01)
        n = len(pcm) // hop
        if n == 0:
            return [], [], ""
        rms = np.sqrt(np.mean(pcm[: n * hop].reshape(n, hop) ** 2, axis=1))
        loud = np.nonzero(rms > 0.06 * (rms.max() + 1e-9))[0]
        if len(loud) == 0:
            return [], [], ""
        s, e = loud[0] * 0.01, (loud[-1] + 1) * 0.01
        wp = self._word_phonemes(text)
        seq = [(p, d) for _, ph in wp for p, d in ph]
        total = sum(d for _, d in seq) or 1
        phonemes, t = [], s
        for p, d in seq:
            dd = (e - s) * d / total
            phonemes.append((p, round(t * 1000, 1), round((t + dd) * 1000, 1)))
            t += dd
        return phonemes, to_visemes(phonemes), text
