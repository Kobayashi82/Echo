"""Option A audition: Paradee voices with speed and pitch variations -> lab/audio/voces/A/*.wav + list.json"""
import json
import time
from pathlib import Path

import soundfile as sf

from k_avatar.tts import TTS

OUT = Path(__file__).resolve().parent.parent / "lab" / "audio" / "voces" / "A"
OUT.mkdir(parents=True, exist_ok=True)

TEXT = ("Oh! You're back! I missed you... well, kind of. "
        "So, what are we breaking today? Please tell me it's not the build again.")

VARIANTS = [
    ("af_heart", 1.00, 1.00, "original"),
    ("af_heart", 1.10, 1.10, ""),
    ("af_heart", 1.10, 1.20, ""),
    ("af_heart", 1.15, 1.25, ""),
    ("af_heart", 1.20, 1.30, ""),
    ("af_heart", 1.10, 1.40, ""),
    ("bf_isabella", 1.00, 1.00, "original"),
    ("bf_isabella", 1.10, 1.15, ""),
    ("bf_isabella", 1.15, 1.25, ""),
]

items, engines = [], {}
for voice, speed, pitch, note in VARIANTS:
    tts = TTS(voice=voice, speed=speed, pitch=pitch)
    t0 = time.perf_counter()
    pcm, sr, _, _ = tts.synthesize(TEXT)
    ms = 1000 * (time.perf_counter() - t0)
    name = f"{voice}_s{speed:.2f}_p{pitch:.2f}.wav"
    sf.write(OUT / name, pcm, sr)
    items.append({"file": f"A/{name}", "label": f"{voice} · velocidad {speed:.2f} · tono {pitch:.2f}" + (f" ({note})" if note else ""),
                  "gen_ms": round(ms), "audio_s": round(len(pcm) / sr, 2)})
    print(items[-1])
(OUT / "list.json").write_text(json.dumps({"text": TEXT, "items": items}, indent=1), encoding="utf-8")
