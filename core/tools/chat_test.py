"""Text client for the core: sends a message, acts as the app (acks playback instantly), prints timings."""
import asyncio
import json
import sys
import time

import websockets


async def connect():
    for _ in range(120):
        try:
            return await websockets.connect("ws://127.0.0.1:8770", max_size=64 * 1024 * 1024)
        except OSError:
            await asyncio.sleep(1)
    raise SystemExit("core not reachable")


async def main(texts):
    async with await connect() as ws:
        muted = False
        while True:
            m = json.loads(await ws.recv())
            if m["type"] == "hello":
                muted = m["config"]["mic"].get("muted", False)
                if m["state"] != "loading":
                    break
            if m["type"] == "status" and m.get("key") == "ready":
                break
        # the mic off while testing, without saving it (the user's own mute button is kept as it was)
        await ws.send(json.dumps({"type": "mute", "on": True, "save": False}))
        try:
            await talk(ws, texts)
        finally:
            await ws.send(json.dumps({"type": "mute", "on": muted, "save": False}))


async def talk(ws, texts):
        for text in texts:
            t0 = time.perf_counter()
            await ws.send(json.dumps({"type": "text", "text": text}))
            print(f"\n> {text}")
            while True:
                m = json.loads(await ws.recv())
                dt = 1000 * (time.perf_counter() - t0)
                if m["type"] == "utterance":
                    dur = len(m["pcm16"]) * 3 / 4 / 2 / m["sample_rate"]
                    print(f"  [{dt:5.0f} ms] ({m['emotion']}) {m['text']}  ({dur:.1f}s audio)")
                    await ws.send(json.dumps({"type": "playback_started", "id": m["id"], "text": m["text"]}))
                    await ws.send(json.dumps({"type": "playback_ended", "id": m["id"]}))
                elif m["type"] == "latency":
                    print("  latencias:", {k: v for k, v in m.items() if k != "type"})
                elif m["type"] in ("error", "status"):
                    print("  ", m)
                elif m["type"] == "state" and m["value"] == "idle":
                    break


asyncio.run(main(sys.argv[1:] or ["Hi Nina! How are you today?", "¿Qué tiempo crees que hará mañana?", "Tell me a short joke about programmers."]))
