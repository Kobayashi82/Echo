"""The user's notes (data/notes.json): short texts, found by words and by meaning."""
from __future__ import annotations

import threading
import time
import uuid

import numpy as np

from . import store
from .memory import keywords

FILE = "notes.json"


class Notes:
    def __init__(self, meaning=None):
        self.meaning = meaning
        self._lock = threading.Lock()
        self.items: list[dict] = store.read_json(FILE, [])

    def _save(self):
        store.write_json(FILE, self.items)

    def all(self) -> list[dict]:
        with self._lock:
            return sorted(self.items, key=lambda n: -n["created"])

    def add(self, text: str) -> dict:
        n = {"id": uuid.uuid4().hex[:6], "text": text.strip(), "created": time.time(), "updated": time.time()}
        with self._lock:
            self.items.append(n)
            self._save()
        return n

    def remove(self, nid: str) -> dict | None:
        with self._lock:
            n = next((x for x in self.items if x["id"] == nid), None)
            if n:
                self.items.remove(n)
                self._save()
            return n

    def restore(self, n: dict):
        with self._lock:
            self.items.append(n)
            self._save()

    def update(self, nid: str, text: str):
        with self._lock:
            for n in self.items:
                if n["id"] == nid:
                    n["text"], n["updated"] = text.strip(), time.time()
            self._save()

    def search(self, query: str) -> list[dict]:
        items = self.all()
        if not query.strip() or not items:
            return items
        exact = [n for n in items if n["id"] == query.strip()]
        if exact:
            return exact
        words = keywords(query)
        by_words = [n for n in items if words & keywords(n["text"])]
        if self.meaning is None:
            return by_words
        sims = self.meaning.similarity(query, [n["text"] for n in items], "document")
        base = float(np.median(sims)) if len(sims) > 2 else 0.15
        by_meaning = [items[i] for i in np.argsort(-sims) if sims[i] >= max(0.25, base + 0.08)]
        return by_words + [n for n in by_meaning if n not in by_words]

    def best(self, which: str) -> dict | None:
        found = self.search(which)
        return found[0] if found else None
