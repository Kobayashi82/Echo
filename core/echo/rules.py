"""Fixed phrases understood without the AI deciding (Spanish and English). They act first; then she answers in her own words
with a note of what was done (so the voice and personality stay hers)."""
from __future__ import annotations

import re

from .memory import plain

_REMEMBER = re.compile(
    r"^(?:(?:por favor|please)\s*,?\s*)?"
    r"(?:recuerda(?:te)?|acuerdate(?: de)?|no te olvides de|(?:apunta|guarda|mete|pon)(?:te)? en (?:tu|la) memoria|"
    r"(?:puedes )?(?:anadir|anade|anadete|anadirte|agrega|agregate|guarda|guardate) (?:a|en) (?:tu|la) memoria|"
    r"(?:add|save|put|store)(?: it)? (?:to|in|into) your memory|"
    r"remember|don'?t forget|keep in mind)"
    r"(?:\s+(?:que|that))?\s*[,:]?\s+(?P<what>.{3,})$")
_FORGET = re.compile(
    r"^(?:(?:por favor|please)\s*,?\s*)?(?:olvida(?:te)?(?: de)?|borra de (?:tu|la) memoria|forget(?: about)?)"
    r"(?:\s+(?:que|that|lo de))?\s*[,:]?\s+(?P<what>.{3,})$")
_WHAT_YOU_KNOW = re.compile(
    r"(?:que|what)\s+(?:sabes|recuerdas|do you (?:know|remember))\s+(?:de|sobre|about)\s+(?:mi|me)\b"
    r"|(?:que|what)\s+(?:tienes|have you got)\s+(?:en|in)\s+(?:tu|your)\s+memor")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", plain(text).strip(" ¿?¡!.,"))


def remember(text: str) -> str | None:
    """«Recuerda que mi gata se llama Luna» -> «mi gata se llama Luna» (original casing)."""
    m = _REMEMBER.match(_clean(text))
    return _original_tail(text, m.group("what")) if m else None


def forget(text: str) -> str | None:
    m = _FORGET.match(_clean(text))
    if not m or re.fullmatch(r"(?:it|eso|lo|todo|everything)", m.group("what").strip()):
        return None
    return _original_tail(text, m.group("what"))


def what_you_know(text: str) -> bool:
    return bool(_WHAT_YOU_KNOW.search(_clean(text)))


def _original_tail(text: str, tail_plain: str) -> str:
    """The same stretch in the original text (accents and capitals kept)."""
    t = text.strip(" ¿?¡!.,")
    n = len(tail_plain)
    return t[-n:] if len(t) >= n else tail_plain
