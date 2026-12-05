"""Timers and reminders: kept in data/timers.json, so they survive a restart. When one is due, on_fire(timer) is
called on the asyncio loop (she says it in her own voice). One that came due while Echo was closed fires at start,
marked late."""
from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid

from . import store

LOG = logging.getLogger("echo")
FILE = "timers.json"


class Timers:
    def __init__(self, on_fire):
        self.on_fire = on_fire
        self._lock = threading.Lock()
        self.items: list[dict] = store.read_json(FILE, [])

    def _save(self):
        store.write_json(FILE, self.items)

    def add(self, seconds: float | None = None, at: float | None = None, label: str = "", kind: str = "timer") -> dict:
        now = time.time()
        due = at if at is not None else now + float(seconds or 0)
        t = {"id": uuid.uuid4().hex[:8], "kind": kind, "label": label.strip(), "created": now, "due": due}
        with self._lock:
            self.items.append(t)
            self.items.sort(key=lambda x: x["due"])
            self._save()
        LOG.info("timers: %s in %.0f s (%s)", kind, due - now, label)
        return t

    def remove(self, tid: str) -> dict | None:
        with self._lock:
            t = next((x for x in self.items if x["id"] == tid), None)
            if t:
                self.items.remove(t)
                self._save()
            return t

    def restore(self, t: dict):
        with self._lock:
            self.items.append(t)
            self.items.sort(key=lambda x: x["due"])
            self._save()

    def pending(self) -> list[dict]:
        with self._lock:
            return list(self.items)

    def find(self, text: str | None) -> list[dict]:
        """The timers a description is about («el de la pizza»); all of them with no description."""
        items = self.pending()
        if not text:
            return items
        from .memory import keywords
        words = keywords(text)
        hits = [t for t in items if words & keywords(t["label"])]
        return hits or ([items[0]] if len(items) == 1 else [])

    async def run(self):
        """Fires what is due; checks twice a second (and at once at start, for what came due while closed)."""
        while True:
            now = time.time()
            due = []
            with self._lock:
                while self.items and self.items[0]["due"] <= now:
                    due.append(self.items.pop(0))
                if due:
                    self._save()
            for t in due:
                t["late"] = now - t["due"] > 60
                try:
                    await self.on_fire(t)
                except Exception:
                    LOG.exception("timers: firing failed")
            await asyncio.sleep(0.5)


def human_left(seconds: float) -> str:
    """«4 min 10 s» style, for the model."""
    s = int(round(seconds))
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    parts = [f"{h} h" if h else "", f"{m} min" if m else "", f"{s} s" if s and not h else ""]
    return " ".join(p for p in parts if p) or "0 s"
