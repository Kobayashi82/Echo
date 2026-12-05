"""Listen only: run Listener + echo for N seconds and print each segment it would accept (with transcription)."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import onnx_asr
from k_avatar.echo import EchoProcessor
from k_avatar.listen import Listener
from k_avatar.voice import PARAKEET_DIR
asr = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", str(PARAKEET_DIR), quantization="int8")
cfg = {"vad_threshold": 0.5, "min_silence_ms": 600, "min_speech_ms": 250, "enabled": True}
from k_avatar.echo import now_tick
import difflib
echo = EchoProcessor()
def end(pcm, info=None):
    if pcm is None: return
    t_end = now_tick(); n = len(pcm)
    ref = echo.ref.read(t_end - n - echo.delay - 16000 // 2, n + 16000)   # what played then (+-0.5 s)
    heard = asr.recognize(pcm, sample_rate=16000); played = asr.recognize(ref, sample_rate=16000) if info["playing"] else ""
    from k_avatar.server import Core
    sim = Core._similar(heard, played) if played else 0
    verdict = "descartado(supr)" if info["playing"] and info["kept"] < 0.35 else ("descartado(eco)" if sim >= 0.6 else "ACEPTADO")
    print(f"  {verdict:16s} kept {info['kept']:.2f} sim {sim:.2f} | micro: «{heard}» | PC: «{played}»", flush=True)
l = Listener(cfg, lambda: None, lambda e: None, end, echo=echo)
l.start(); time.sleep(float(sys.argv[1]) if len(sys.argv) > 1 else 30); l.stop()
