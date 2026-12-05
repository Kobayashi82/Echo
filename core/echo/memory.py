"""What Echo remembers about the user (ported from K-Desktop's MemoryStore + TalkMemory).

- Before answering, what comes to mind goes into her instructions: memories sharing words with what you said or standing
  out by meaning, plus the most important facts (at most `memory.recall`).
- After each exchange the same LLM reads it and proposes what is worth remembering for months; only what YOU said about
  yourself, checked against your words (grounded), at most two per exchange.
- «Remember that…» / «forget that…» / «what do you know about me?» are fixed rules (see rules.py).

Memories are short facts in English, third person («The user has a cat called Luna»): she reads them.
Stored in data/memory.json. Thread-safe.
"""
from __future__ import annotations

import json
import logging
import math
import re
import threading
import unicodedata
import uuid

import numpy as np

from . import store
from .meaning import Meaning, zscores

LOG = logging.getLogger("echo")
FILE = "memory.json"
CAPACITY = 250
MAX_LENGTH = 200
LEARNED_PER_EXCHANGE = 2
LEARNED_IMPORTANCE = 0.8      # what she learns by herself never outranks what you asked her to remember
SAID_IMPORTANCE = 0.9
KINDS = ("fact", "like", "event")

STOP = set("""
a an the and or but of to in on at by for with from as is are was were be been being am do does did have has had i you he she
it we they me him her us them my your his its our their this that these those there here what which who whom when where why how
not no yes so if then than too very can could would should will just also about into over under again more most some any all
user users
el la los las un una unos unas y o pero de del al a en con por para como es son era fue ser estar esta este esto estos estas eso
ese esa mi mis tu tus su sus que qué quien cuando donde porque muy mas más ya no si sí lo le les me te se nos yo tú él ella
""".split())


def plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", plain(text)) if (len(w) >= 3 or w.isdigit()) and w not in STOP}


def names_and_numbers(text: str) -> set[str]:
    """Proper names and numbers in a fact: they must come from what the user said, not be made up."""
    words = re.findall(r"\w+", text)
    out = {plain(w) for w in words[1:] if w[:1].isupper() and plain(w) not in STOP}
    out |= {w for w in words if any(c.isdigit() for c in w)}
    return out


LEARN_PROMPT = """You read one exchange between a user and their AI companion. Extract ONLY new, lasting facts about the USER worth remembering for months: their name, family, pets, work or studies, tastes and hobbies, health, important dates and plans.
Only what the user says about themselves, never what the assistant says. No greetings, passing moods, questions, one-off requests, nothing about the assistant (nor complaints or opinions about her), nothing read from a screen or a web page. Do not repeat what is already known.
Write each fact in English, as a short sentence in the third person ("The user is called Marcos", "The user loves coffee").
Answer ONLY with JSON: {"memories":[{"text":"...","kind":"fact|like|event","importance":0.0-1.0}]}
If there is nothing new, answer {"memories":[]}."""

REPHRASE_PROMPT = """The user asks their AI companion to remember what follows. Rewrite it as one or more short facts about the user, in English and in the third person, without adding, removing or judging anything. For example "me llamo Marcos y tengo 30 años" gives "The user is called Marcos" and "The user is 30 years old". The examples are not facts about this user: write only what the user says.
Answer ONLY with JSON: {"memories":[{"text":"...","kind":"fact|like|event"}]}"""


def parse_candidates(reply: str) -> list[dict]:
    """The model's answer read with tolerance: the JSON object even with text around it."""
    a, b = reply.find("{"), reply.rfind("}")
    if a < 0 or b <= a:
        return []
    try:
        items = json.loads(reply[a:b + 1]).get("memories", [])
    except ValueError:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        text = it if isinstance(it, str) else it.get("text") if isinstance(it, dict) else None
        if not text or not text.strip() or len(text) > MAX_LENGTH:
            continue
        kind = it.get("kind") if isinstance(it, dict) and it.get("kind") in KINDS else "fact"
        try:
            imp = min(1.0, max(0.0, float(it.get("importance", 0.5)))) if isinstance(it, dict) else 0.5
        except (TypeError, ValueError):
            imp = 0.5
        out.append({"text": text.strip(), "kind": kind, "importance": imp})
    return out


class Memory:
    def __init__(self, meaning: Meaning | None):
        self.meaning = meaning
        self._lock = threading.Lock()
        self.items: list[dict] = store.read_json(FILE, [])

    # ---------- reading ----------
    def all(self) -> list[dict]:
        with self._lock:
            return sorted(self.items, key=lambda m: -m["created"])

    def _value(self, m: dict, now: float) -> float:
        """How much a memory is worth keeping/recalling: importance, used, and not stale (events fade)."""
        age_days = (now - m.get("created", now)) / 86400
        fade = math.exp(-age_days / 120) if m.get("kind") == "event" else 1.0
        return m.get("importance", 0.5) * fade + 0.05 * math.log1p(m.get("recall_count", 0))

    def recall(self, query: str, count: int = 4) -> list[dict]:
        with self._lock:
            items = list(self.items)
        if not items or count <= 0:
            return []
        now = store.now()
        words = keywords(query)
        boost = np.zeros(len(items))
        if self.meaning is not None and len(items) >= 2:
            try:
                z = zscores(self.meaning.similarity(query, [m["text"] for m in items]))
                boost = np.clip(z - 1.0, 0, None)       # only what really stands out, not everything a little
            except Exception as e:
                LOG.warning("memory: no meaning for recall: %s", e)
        scored = []
        for m, b in zip(items, boost):
            overlap = len(words & keywords(m["text"])) if words else 0
            if overlap or b > 0:
                scored.append((overlap * 1.5 + float(b) + self._value(m, now), m))
        scored.sort(key=lambda p: -p[0])
        core = sorted((m for m in items if m["kind"] == "fact" and m.get("importance", 0) >= 0.8),
                      key=lambda m: -self._value(m, now))[:2]
        chosen, seen = [], set()
        for m in [m for _, m in scored] + core:
            if m["id"] not in seen:
                chosen.append(m); seen.add(m["id"])
            if len(chosen) >= count:
                break
        with self._lock:
            for m in chosen:
                m["last_recalled"] = now
                m["recall_count"] = m.get("recall_count", 0) + 1
            if chosen:
                store.write_json(FILE, self.items)
        return chosen

    def find(self, text: str) -> list[dict]:
        """The memories a description is about («forget about my cat»: its name and its age), best first.
        Searched by meaning; only what clearly stands out over the rest counts (nothing, for «my car» with no car)."""
        with self._lock:
            items = list(self.items)
        if not items:
            return []
        if self.meaning is not None:
            sims = self.meaning.similarity(text, [m["text"] for m in items], "document")
            best, base = float(sims.max()), float(np.median(sims)) if len(sims) > 2 else 0.15
            if best < 0.25 or best - base < 0.08:
                return []
            cut = max(best - 0.08, base + 0.08)
            return [items[i] for i in np.argsort(-sims) if sims[i] >= cut]
        words = keywords(text)
        return [m for m in items if words & keywords(m["text"])]

    # ---------- writing ----------
    def add(self, text: str, kind: str = "fact", importance: float = 0.5, source: str = "manual") -> tuple[dict, bool]:
        """Adds a memory, or refreshes the one that already says the same. Returns (memory, is_new)."""
        text = text.strip().rstrip(".") + "."
        kind = kind if kind in KINDS else "fact"
        dup = self._same_as(text)
        now = store.now()
        with self._lock:
            if dup is not None:
                dup["text"], dup["updated"] = text, now
                dup["importance"] = max(dup.get("importance", 0.5), importance)
                store.write_json(FILE, self.items)
                return dup, False
            m = {"id": uuid.uuid4().hex[:12], "text": text, "kind": kind, "importance": round(importance, 2),
                 "source": source, "created": now, "updated": now, "last_recalled": 0, "recall_count": 0}
            self.items.append(m)
            if len(self.items) > CAPACITY:       # forget the least valuable thing she learned by herself
                learned = [x for x in self.items if x.get("source") == "learned"] or self.items
                self.items.remove(min(learned, key=lambda x: self._value(x, now)))
            store.write_json(FILE, self.items)
        return m, True

    def _same_as(self, text: str) -> dict | None:
        with self._lock:
            items = list(self.items)
        if not items:
            return None
        if self.meaning is not None:
            sims = self.meaning.similarity(text, [m["text"] for m in items], "similar")
            i = int(np.argmax(sims))
            return items[i] if sims[i] >= 0.92 else None
        k = keywords(text)
        return next((m for m in items if keywords(m["text"]) == k), None)

    def update(self, mid: str, **fields) -> dict | None:
        with self._lock:
            m = next((x for x in self.items if x["id"] == mid), None)
            if m is None:
                return None
            for k in ("text", "kind", "importance"):
                if k in fields and fields[k] is not None:
                    m[k] = fields[k]
            m["updated"] = store.now()
            store.write_json(FILE, self.items)
            return m

    def remove(self, mid: str) -> dict | None:
        with self._lock:
            m = next((x for x in self.items if x["id"] == mid), None)
            if m is not None:
                self.items.remove(m)
                store.write_json(FILE, self.items)
            return m

    def clear(self):
        with self._lock:
            self.items = []
            store.write_json(FILE, self.items)

    # ---------- learning ----------
    def grounded(self, fact: str, said: str) -> bool:
        """Whether a fact comes from what was said: same meaning, and no name or number that wasn't there."""
        heard = plain(said)
        if any(w not in heard for w in names_and_numbers(fact)):
            return False
        if self.meaning is None:
            return bool(keywords(fact) & keywords(said))
        # what was said as the query, the fact as what is found: unrelated pairs score ~0.1-0.2, real ones 0.35+
        return float(self.meaning.similarity(said, [fact], "document")[0]) >= 0.3
