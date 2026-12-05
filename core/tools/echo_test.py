"""Play a clip through the speakers while recording the mic; compare raw vs echo-cancelled."""
import sys
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
import torch
from silero_vad import load_silero_vad

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from k_avatar.echo import EchoProcessor, now_tick, FRAME, SR  # noqa: E402

clip = Path(__file__).resolve().parents[2] / "lab" / "audio" / "nina1.wav"
x, sr = sf.read(clip, dtype="float32")
x = np.concatenate([x, x])  # ~9 s

echo = EchoProcessor()
time.sleep(0.5)
raw, clean, det, q, ticks = [], [], [], [], []
lock = threading.Lock()


def cb(indata, frames, t, status):
    q.append((indata[:, 0].copy(), now_tick() - frames))


stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=FRAME, callback=cb, latency="low")
stream.start()
time.sleep(0.3)
sd.play(x, sr)
t_end = time.time() + len(x) / sr + 0.8
while time.time() < t_end or q:
    if not q:
        time.sleep(0.005); continue
    f, tick = q.pop(0)
    c, dd = echo.process(f, tick)
    raw.append(f); ticks.append(tick); clean.append(c); det.append(dd)
stream.stop()
raw, clean, det = np.concatenate(raw), np.concatenate(clean), np.concatenate(det)
vad = load_silero_vad(onnx=True)


def vad_max(y):
    vad.reset_states(); ps = []
    for i in range(0, len(y) - 512, 512):
        ps.append(float(vad(torch.from_numpy(y[i:i + 512]), SR).item()))
    ps = np.array(ps); return ps.max(), (ps > 0.5).mean()


rms = lambda y: float(np.sqrt(np.mean(y ** 2)))
skip = SR * 3  # let the filter converge
print(f"loopback: {'ok' if echo.ref.running else echo.ref.error}  delay estimado {1000 * echo.delay / SR:.0f} ms")
print(f"micro crudo rms {rms(raw[skip:]):.4f} -> limpio {rms(clean[skip:]):.4f}  (reduccion {20 * np.log10(rms(raw[skip:]) / max(rms(clean[skip:]), 1e-9)):.1f} dB)")
for name, y in (("crudo", raw), ("limpio", clean), ("detector", det)):
    m, f = vad_max(y[skip:]); print(f"VAD {name:9s} (tras 3 s) max {m:.2f}, voz {100 * f:.0f}%")
# simulated user voice over the echo: does the detector still hear it?
other, osr = sf.read(Path(__file__).resolve().parents[2] / "lab" / "audio" / "line1.wav", dtype="float32")
import soxr
other = soxr.resample(other, osr, SR)[: SR * 3] * 0.6
mix = raw.copy(); mix[SR * 5: SR * 5 + len(other)] += other
echo2 = EchoProcessor(); echo2.delay = echo.delay
time.sleep(0.2)
# offline re-run needs the same reference: reuse echo's ring
echo2.ref = echo.ref
d2 = np.concatenate([echo2.process(mix[i:i + FRAME], ticks[i // FRAME])[1] for i in range(0, len(mix) - FRAME + 1, FRAME)])
seg = d2[SR * 5: SR * 8]
m, f = vad_max(seg); print(f"VAD detector con TU voz simulada encima: max {m:.2f}, voz {100 * f:.0f}%")
print(f"suprimido rms {rms(det[skip:]):.4f}")
out = Path(__file__).resolve().parents[2] / "lab" / "audio" / "echo_test"
out.mkdir(exist_ok=True)
sf.write(out / "raw.wav", raw, SR); sf.write(out / "clean.wav", clean, SR)
# reference over the same span, on the clock (no delay applied), and the mic ticks
ref = echo.ref.read(ticks[0], len(raw))
sf.write(out / "ref.wav", ref, SR)
np.save(out / "ticks.npy", np.array(ticks))
print("ticks: span", (ticks[-1] - ticks[0]) / SR, "s for", len(raw) / SR, "s of samples; steps", np.unique(np.diff(ticks))[:8])
