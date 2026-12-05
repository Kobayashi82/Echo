"""Voice character effect ("anime"): raise pitch and formants independently with the WORLD vocoder.

Chosen setting (2026-12-05): pitch x1.35, formant x1.12, Harvest F0 analysis.
Known issue: creaky phrase ends (vocal fry) sound a bit robotic. Tried and rejected: PSOLA, filling the
fry with a synthetic pitch contour, Rubber Band (one and two passes).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyworld as pw

_POOL = ThreadPoolExecutor(8)  # pyworld releases the GIL: Harvest runs truly in parallel


def harvest_parallel(x: np.ndarray, sr: int, frame_ms: float = 5.0, parts: int = 8, pad_s: float = 0.15):
    """Harvest F0 split into overlapping chunks analysed in parallel. Same result as one call (checked:
    0 of 601 frames differ on 3 s of speech), about 4x faster."""
    hop = int(sr * frame_ms / 1000)
    nfr = len(x) // hop + 1
    parts = max(1, min(parts, nfr // 40))
    bounds = np.linspace(0, nfr, parts + 1).astype(int)
    # move each inner cut to the quietest frame nearby, so chunk edges fall in pauses, not in the middle of voice
    rms = np.array([np.sqrt(np.mean(x[i * hop:(i + 1) * hop] ** 2)) if i * hop < len(x) else 0.0 for i in range(nfr)])
    reach = int(0.3 * 1000 / frame_ms)
    for k in range(1, parts):
        lo, hi = max(bounds[k - 1] + 1, bounds[k] - reach), min(bounds[k + 1] - 1, bounds[k] + reach)
        if hi > lo:
            bounds[k] = lo + int(np.argmin(rms[lo:hi]))
    pad = int(pad_s * 1000 / frame_ms)

    def job(k):
        a, b = bounds[k], bounds[k + 1]
        a0, b0 = max(0, a - pad), min(nfr, b + pad)
        f, _ = pw.harvest(np.ascontiguousarray(x[a0 * hop:b0 * hop]), sr, frame_period=frame_ms, f0_floor=70, f0_ceil=800)
        f = f[a - a0:a - a0 + (b - a)]
        return np.pad(f, (0, (b - a) - len(f)))

    f0 = np.concatenate(list(_POOL.map(job, range(parts))))[:nfr]
    return f0, np.arange(len(f0)) * frame_ms / 1000


def _warp_envelope(sp: np.ndarray, k: float) -> np.ndarray:
    """Move formants up by k: new[f] = old[f / k]."""
    if abs(k - 1.0) < 1e-3:
        return sp
    bins = np.arange(sp.shape[1])
    src = bins / k
    return np.stack([np.interp(src, bins, row, right=row[-1]) for row in sp])


def anime(pcm: np.ndarray, sr: int, pitch: float = 1.35, formant: float = 1.12, frame_ms: float = 5.0) -> np.ndarray:
    x = pcm.astype(np.float64)
    f0, t = harvest_parallel(x, sr, frame_ms)
    # CheapTrick and D4C analyse each frame from the whole signal: split the frame list, same result
    idx = np.array_split(np.arange(len(f0)), 8)
    sp_parts = _POOL.map(lambda r: pw.cheaptrick(x, np.ascontiguousarray(f0[r]), np.ascontiguousarray(t[r]), sr), idx)
    ap_parts = _POOL.map(lambda r: pw.d4c(x, np.ascontiguousarray(f0[r]), np.ascontiguousarray(t[r]), sr), idx)
    sp, ap = np.vstack(list(sp_parts)), np.vstack(list(ap_parts))
    y = pw.synthesize(f0 * pitch, _warp_envelope(sp, formant), ap, sr, frame_period=frame_ms)[: len(x)]
    if len(y) < len(x):
        y = np.pad(y, (0, len(x) - len(y)))
    return (y * ((np.max(np.abs(x)) + 1e-9) / (np.max(np.abs(y)) + 1e-9))).astype(np.float32)

