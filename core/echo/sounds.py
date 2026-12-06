"""Names by how they sound: what Parakeet writes for a name it doesn't know («cron» for Chrome, «ain» for AIMP,
«espotifai» for Spotify, «estim» for Steam) still finds it. Used only where a name is expected (a program to open or
close, a player): the rest of what you say is never rewritten.

A word becomes a rough phonetic key (Spanish ears on English names: c/k/q, s/z, b/v, i/y, m/n alike, h silent, an
«e» before s+consonant dropped, double letters single), and keys are compared by edit distance.
"""
from __future__ import annotations

import re
import unicodedata

_RULES = [
    (r"^e(?=s[^aeiou])", ""),        # «estim», «espotifai»: the e Spanish speakers put before s+consonant
    (r"ph", "f"), (r"ch", "k"), (r"sh", "s"), (r"th", "t"), (r"ck", "k"), (r"qu", "k"), (r"gu(?=[ei])", "g"),
    (r"c(?=[ei])", "s"), (r"[cq]", "k"), (r"z", "s"), (r"x", "ks"), (r"v", "b"), (r"w", "u"), (r"ll", "i"), (r"y", "i"),
    (r"j", "h"), (r"h", ""), (r"m", "n"), (r"ee|ea", "i"), (r"oo", "u"), (r"ai|ay|ei", "e"), (r"ou|au", "o"),
    (r"(.)\1+", r"\1"),
]


def plain(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def key(s: str) -> str:
    k = re.sub(r"[^a-z]", "", plain(s))
    for pat, rep in _RULES:
        k = re.sub(pat, rep, k)
    return k


def _lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def alike(a: str, b: str) -> float:
    """How alike two names sound, 0..1."""
    ka, kb = key(a), key(b)
    if not ka or not kb:
        return 0.0
    score = 1 - _lev(ka, kb) / max(len(ka), len(kb))
    # a short name heard without its last sound («ain», «eim» for AIMP): one starts the other, one letter apart
    if min(len(ka), len(kb)) >= 2 and abs(len(ka) - len(kb)) == 1 and (ka.startswith(kb) or kb.startswith(ka)):
        score = max(score, 0.78)
    return score


def best(heard: str, names, least: float = 0.72) -> tuple[str, float] | None:
    """The name among `names` that sounds most like `heard`: compared whole and word by word («Google Chrome» is also
    just «Chrome»), so a short word heard can match one word of a long name. None under `least`."""
    if len(key(heard)) < 2:
        return None
    top = None
    for n in names:
        parts = [n] + [w for w in re.split(r"[\s\-_.:()]+", n) if len(key(w)) >= 3]
        s = max(alike(heard, p) for p in parts)
        if s > (top[1] if top else 0) or (top and s == top[1] and len(n) < len(top[0])):
            top = (n, s)
    return top if top and top[1] >= least else None
