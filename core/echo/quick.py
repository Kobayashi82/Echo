"""Fixed phrases, answered at once without the AI deciding (ported from K-Desktop's QuickRules).

The WHOLE order must fit one way of saying it (phrases.json, Spanish and English), after taking off her name, fillers
(«oye», «por favor»), a polite start («¿puedes…?») and leads («sí», «te he dicho que»). Anything else goes to the AI.
Patterns: alternatives with «|», optional words in [brackets], gaps {text} (anything), {app} (a short name) and {dur}
(a duration: «cinco minutos», «media hora», «1 hora y media»).
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PHRASES = Path(__file__).with_name("phrases.json")
KINDS = ["cancelTimer", "timer", "time", "note", "undo", "repeat", "thinkAgain", "wrong", "cancel", "whatsPlaying", "playMusic",
         "weatherWeek", "weatherTomorrow", "weather", "openApp", "openWeb"]      # order: the more specific first
MAX_APP_WORDS = 4


@dataclass
class Quick:
    kind: str
    seconds: float | None = None
    text: str | None = None          # the {text}/{app} gap, as it was said


def fold(text: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    t = re.sub(r"[¿?¡!.,;:\"«»()]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


NUMBERS = {
    "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9,
    "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17,
    "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veinticinco": 25, "treinta": 30, "cuarenta": 40, "cuarenta y cinco": 45,
    "cincuenta": 50, "sesenta": 60, "noventa": 90, "cien": 100,
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "twenty five": 25, "thirty": 30, "forty": 40,
    "forty five": 45, "fifty": 50, "sixty": 60, "ninety": 90, "a hundred": 100,
}


class Phrasebook:
    def __init__(self, lang: str, data: dict):
        self.lang = lang
        self.units = {k: float(v) for k, v in (p.split("=") for p in data["units"].split())}
        self.durations = {fold(k): float(v) for k, v in (p.split("=") for p in data["durations"].split("|"))}
        self.half = [fold(h) for h in data["half"].split("|")]
        self.lead_words = [fold(x) for key in ("fillers", "polite", "leads") for x in data[key].split("|")]
        self.lead_words.sort(key=len, reverse=True)
        # within a kind, the longest wording first: «apunta que {text}» before «apunta {text}» (the «que» is not the note)
        literal = lambda p: len(re.sub(r"\{\w+\}|\[[^\]]*\]", "", p))
        self.patterns = [(k, self._compile(p)) for k in KINDS for p in sorted(data[k].split("|"), key=literal, reverse=True)]

    def _compile(self, pattern: str) -> re.Pattern:
        """«pon [un] temporizador de {dur}» -> ^pon (?:un )?temporizador de (?P<dur>.+?)$ (spaces handled per piece)."""
        pieces: list[tuple[str, bool]] = []          # (regex, optional)
        for tok in re.split(r"(\{text\}|\{app\}|\{dur\}|\[[^\]]+\])", fold_keep(pattern)):
            tok = tok.strip()
            if not tok:
                continue
            if tok == "{text}":
                pieces.append((r"(?P<text>.+?)", False))
            elif tok == "{app}":
                pieces.append((r"(?P<app>\S+(?: \S+){0,%d})" % (MAX_APP_WORDS - 1), False))
            elif tok == "{dur}":
                pieces.append((r"(?P<dur>.+?)", False))
            elif tok.startswith("["):
                pieces.append((re.escape(fold(tok[1:-1])), True))
            else:
                pieces.append((re.escape(tok), False))
        rx = ""
        for i, (piece, optional) in enumerate(pieces):
            last = i == len(pieces) - 1
            if optional:
                rx = rx[:-1] + f"(?: {piece})?" + ("" if last else " ") if last else rx + f"(?:{piece} )?"
            else:
                rx += piece + ("" if last else " ")
        return re.compile("^" + rx.strip() + "$")

    def variants(self, text: str, names: list[str]) -> list[str]:
        """The order, then the order without her name and each lead word taken off its start, one at a time
        («oye, ¿puedes decirme qué hora es?» -> … -> «decirme que hora es»); «que» is a lead word AND starts «qué hora es»,
        so the whole text is tried first."""
        t = fold(text)
        for n in names:
            if t.startswith(n + " "):
                t = t[len(n):].strip()
            if t.endswith(" " + n):
                t = t[: -len(n)].strip()
        out = [t]
        while True:
            for w in self.lead_words:
                if t.startswith(w + " "):
                    t = t[len(w):].strip()
                    out.append(t)
                    break
            else:
                return out

    def duration(self, text: str) -> float | None:
        """Seconds of a duration that is ALL the text: «5 minutos», «media hora», «una hora y media», «2 horas y 10 minutos»."""
        t = fold(text)
        if t in self.durations:
            return self.durations[t]
        units = "|".join(sorted(map(re.escape, self.units), key=len, reverse=True))
        half = "|".join(map(re.escape, self.half))
        num = r"(\d+(?:[.,]\d+)?|[a-z]+(?: y [a-z]+)?)"
        part = rf"{num} ?({units})(?: ({half}))?"
        if not re.fullmatch(rf"{part}(?:(?: y|,)? {part})*", t):
            return None
        total = 0.0
        for m in re.finditer(part, t):
            n_txt = m.group(1)
            n = float(n_txt.replace(",", ".")) if n_txt[0].isdigit() else NUMBERS.get(n_txt)
            if n is None:
                return None
            unit = self.units[m.group(2)]
            total += n * unit + (unit / 2 if m.group(3) else 0)
        return total or None

    def match(self, text: str, names: list[str]) -> Quick | None:
        for t in self.variants(text, names):
            q = self._match(text, t)
            if q:
                return q
        return None

    def _match(self, text: str, t: str) -> Quick | None:
        if not t:
            return None
        for kind, rx in self.patterns:
            m = rx.match(t)
            if not m:
                continue
            g = m.groupdict()
            seconds = None
            if "dur" in g and g["dur"] is not None:
                seconds = self.duration(g["dur"])
                if seconds is None:
                    continue
            gap = g.get("text") or g.get("app")
            if kind in ("openApp", "openWeb") and gap and len(gap.split()) > MAX_APP_WORDS:
                continue
            return Quick(kind, seconds, _original(text, gap) if gap else None)
        return None


def fold_keep(pattern: str) -> str:
    """fold() for a pattern, keeping its gaps and [optional] parts."""
    parts = re.split(r"(\{text\}|\{app\}|\{dur\}|\[[^\]]+\])", pattern)
    return " ".join(p if (p.startswith("{") or p.startswith("[")) else fold(p) for p in parts if p.strip())


def _original(text: str, gap_folded: str) -> str:
    """The gap as it was said (accents and capitals): the same words at the end-most place they fold to."""
    words = re.findall(r"\S+", text)
    n = len(gap_folded.split())
    for i in range(len(words) - n, -1, -1):
        if fold(" ".join(words[i:i + n])) == gap_folded:
            return " ".join(words[i:i + n]).strip(" ¿?¡!.,;:")
    return gap_folded


@lru_cache(maxsize=None)
def _books() -> dict[str, Phrasebook]:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    return {lang: Phrasebook(lang, d) for lang, d in data.items()}


def match(text: str, names: list[str]) -> Quick | None:
    """The fixed phrase the whole order is, in Spanish or English; None: it goes to the AI."""
    folded_names = [fold(n) for n in names if n]
    for book in _books().values():
        q = book.match(text, folded_names)
        if q:
            return q
    return None
