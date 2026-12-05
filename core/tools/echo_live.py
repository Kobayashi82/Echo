"""Listen only (plays nothing): run the echo canceller on whatever the PC is playing for N seconds and report."""
import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
import torch
from silero_vad import load_silero_vad

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from k_avatar import echo as E  # noqa: E402

secs = float(sys.argv[1]) if len(sys.argv) > 1 else 20
resets, delays = [], []
orig_check = E.EchoProcessor._check_delay


def check(self):
    before = self.delay
    orig_check(self)
    delays.append(self.delay)
    if self.delay != before:
        resets.append((round(time.perf_counter(), 1), before, self.delay))


E.EchoProcessor._check_delay = check
echo = E.EchoProcessor()
time.sleep(0.5)
q, raw, clean, det, lv = [], [], [], [], []
stream = sd.InputStream(samplerate=E.SR, channels=1, dtype="float32", blocksize=E.FRAME, latency="low",
                        callback=lambda d, f, t, s: q.append((d[:, 0].copy(), E.now_tick() - f)))
stream.start()
t_end = time.time() + secs
while time.time() < t_end:
    if not q:
        time.sleep(0.003); continue
    f, tick = q.pop(0)
    c, d = echo.process(f, tick)
    raw.append(f); clean.append(c); det.append(d); lv.append(echo.ref_level)
stream.stop()
raw, clean, det = map(np.concatenate, (raw, clean, det))
vad = load_silero_vad(onnx=True)


def vad_rate(y):
    vad.reset_states()
    p = np.array([float(vad(torch.from_numpy(y[i:i + 512]), E.SR).item()) for i in range(0, len(y) - 512, 512)])
    return p.max(), (p > 0.5).mean()


rms = lambda y: float(np.sqrt(np.mean(y ** 2)))
print(f"referencia (lo que suena): nivel medio {np.mean(lv):.4f}, loopback {'ok' if echo.ref.running else echo.ref.error}")
print(f"retraso final {1000 * echo.delay / E.SR:.0f} ms; estimaciones {[round(1000 * d / E.SR) for d in delays]}")
print(f"reinicios del filtro: {len(resets)}  {resets[:8]}")
s = E.SR * 5
print(f"micro {rms(raw[s:]):.4f} -> limpio {rms(clean[s:]):.4f} ({20 * np.log10(rms(raw[s:]) / max(rms(clean[s:]), 1e-9)):.1f} dB)")
for n, y in (("crudo", raw), ("limpio", clean), ("detector", det)):
    m, f = vad_rate(y[s:]); print(f"VAD {n:8s} max {m:.2f} voz {100 * f:.0f}%")
out = Path(__file__).resolve().parents[2] / "logs" / "echo_live"
out.mkdir(parents=True, exist_ok=True)
sf.write(out / "raw.wav", raw, E.SR); sf.write(out / "det.wav", det, E.SR)
sf.write(out / "ref.wav", echo.ref.read(E.now_tick() - len(raw) - E.SR // 2, len(raw)), E.SR)
