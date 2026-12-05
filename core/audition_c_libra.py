"""Option C1 audition: Libra TTS voices x styles. Run with Libra's Python: python audition_c_libra.py <model_dir> <out_dir>"""
import json
import sys
import time
from pathlib import Path

from libra_tts import LibraTTS

model_dir, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
TEXT = ("Oh! You're back! I missed you... well, kind of. "
        "So, what are we breaking today? Please tell me it's not the build again.")
FIRST = "Oh! You're back!"

VARIANTS = [("nina", None), ("nina", "cheerful"), ("nina", "wry"),
            ("sofia", "cheerful"), ("aliya", "cheerful"), ("aliya", "wry"),
            ("maya", None), ("maya", "cheerful"), ("maya", "excited")]

tts = LibraTTS(model_dir)
tts.synthesize("Hi.", voice="nina")  # warm up (CUDA graphs)
items = []
for voice, style in VARIANTS:
    kw = {"voice": voice, "lang": "en"}
    if style:
        kw["style"] = style
    t0 = time.perf_counter(); tts.synthesize(FIRST, **kw); first_ms = 1000 * (time.perf_counter() - t0)
    t0 = time.perf_counter(); audio = tts.synthesize(TEXT, **kw); ms = 1000 * (time.perf_counter() - t0)
    name = f"libra_{voice}_{style or 'default'}.wav"
    tts.save(str(out / name), audio)
    import soundfile as sf
    dur = sf.info(str(out / name)).duration
    items.append({"file": f"C/{name}", "label": f"Libra · {voice} · estilo {style or 'normal'}",
                  "gen_ms": round(ms), "audio_s": round(dur, 2), "first_phrase_ms": round(first_ms)})
    print(items[-1], flush=True)
(out / "list.json").write_text(json.dumps({"text": TEXT, "items": items}, indent=1), encoding="utf-8")
