"""Sends written orders to the running core, one after another, and shows what happened with each: the fixed phrase or
tool decision, the tools run and what she said (from logs/core.log). Usage: uv run python tools/turn_test.py "order" ...
The app must be open (it plays her voice and reports when each sentence has been played)."""
import asyncio
import json
import sys
import time
from pathlib import Path

import websockets

LOG = Path(__file__).resolve().parents[2] / "logs" / "core.log"
KEYS = ("fixed phrase", "tools:", "tool ", "claims:", "reply:", "latency", "turn failed", "Error", "confirm")


async def main(orders):
    async with websockets.connect("ws://127.0.0.1:8770", max_size=64 * 1024 * 1024) as ws:
        for order in orders:
            start = LOG.stat().st_size
            await ws.send(json.dumps({"type": "text", "text": order}))
            t0, busy = time.time(), False
            while time.time() - t0 < 90:
                try:
                    m = json.loads(await asyncio.wait_for(ws.recv(), 1))
                except asyncio.TimeoutError:
                    continue
                if m.get("type") == "state":
                    busy = busy or m["value"] in ("thinking", "speaking")
                    if busy and m["value"] == "idle":
                        break
            await asyncio.sleep(0.5)
            with open(LOG, encoding="utf-8", errors="replace") as f:
                f.seek(start)
                lines = [ln.rstrip()[24:] for ln in f if any(k in ln for k in KEYS)]
            print(f"\n» {order}   ({time.time() - t0:.1f} s)")
            for ln in lines:
                print("   ", ln[:260])


asyncio.run(main(sys.argv[1:]))
