"""Plays nina clips through the speakers while the listener runs: she must not 'hear' herself."""
import sys, time, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np, sounddevice as sd, soundfile as sf
from k_avatar.echo import EchoProcessor
from k_avatar.listen import Listener
A = Path(__file__).resolve().parents[2] / "lab" / "audio"
x = np.concatenate([sf.read(A / f"nina{i}.wav", dtype="float32")[0] for i in (1, 2, 4)])
cfg = {"vad_threshold": 0.5, "min_silence_ms": 600, "min_speech_ms": 250, "enabled": True}
ev = []
echo = EchoProcessor()
if len(sys.argv) > 1: echo.g2 = float(sys.argv[1]); echo.g2_n = 30
l = Listener(cfg, lambda: ev.append(("START", round(time.time() - t0, 2), round(echo.talk_ratio(), 2))), lambda e: None,
             lambda pcm, info=None: ev.append(("END", round(time.time() - t0, 2), {k: v for k, v in (info or {}).items() if k != "ref"})), echo=echo)
t0 = time.time(); l.start(); time.sleep(1.0)
sd.play(x, 24000); sd.wait(); time.sleep(1.0); l.stop()
print(f"reproducido {len(x)/24000:.1f}s; ganancia eco aprendida g2={echo.g2}")
print("eventos:", ev or "ninguno (no se oyó a sí misma)")
