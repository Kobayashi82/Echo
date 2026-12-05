"""What she says she did, checked against what her tools really did in that turn (K-Desktop's ActionClaims).

A sentence claiming a kind of action (set a timer, noted, opened, changed the volume, paused, remembered, deleted) with no
tool of that kind having worked in the turn is not said; an honest line goes at the end instead. A sentence that denies
(«no he podido…», «I can't…») is left alone. Spanish and English."""
from __future__ import annotations

import re

from .memory import plain

CLAIMS = {
    "timer": [r"\b(i'?ve|i have|i'?ll|all) set (a|the|your|up)\b.*\b(timer|reminder|alarm)", r"\btimer (is|has been) set",
              r"\breminder (is|has been) set", r"\bi('?ll| will) (remind|let) you\b", r"\breminder for\b",
              r"\b(he puesto|te he puesto|pongo|ya esta puesto|listo,? el) .*\b(temporizador|recordatorio|alarma|aviso)",
              r"\b(temporizador|recordatorio|alarma) (puesto|programado|listo)", r"\bte (aviso|lo recuerdo|recordare|avisare) (en|a las|dentro|el)"],
    "note": [r"\b(i'?ve|i have) (noted|written|saved|added) (it|that|down|this)", r"\bnoted\b", r"\b(added|saved) (it )?to your notes",
             r"\b(lo )?he (apuntado|anotado|guardado)", r"\b(apuntado|anotado)\b", r"\bnota (guardada|creada|apuntada)"],
    "open": [r"\b(i'?ve|i have|i) (just )?(opened|launched)\b", r"\b(opening|launching) (it|that|now|\w+ for you)", r"\b(is|it'?s) (now )?open\b",
             r"\b(he|te he) (abierto|lanzado|arrancado)", r"\b(abierto|abriendo)\b.*\b(ya|listo|para ti)", r"\bya (esta|tienes) abiert"],
    "volume": [r"\b(turned|turning|put) (the volume|it) (up|down)", r"\bvolume (is )?(now )?(at|up|down|set)", r"\bmuted\b|\bunmuted\b",
               r"\b(he |ya )?(subido|bajado|silenciado) (el volumen|el sonido)", r"\bvolumen (al|subido|bajado|puesto)"],
    "media": [r"\b(i'?ve|i have) (paused|resumed|skipped|stopped)", r"\b(paused|skipped to the next)", r"\b(he |lo he )?(pausado|reanudado|parado|saltado)",
              r"\bsiguiente cancion (puesta|ya)"],
    "memory": [r"\bi'?ll remember (that|it)\b", r"\b(saved|stored) (it |that )?(in|to) my memory", r"\blo (recordare|tendre en cuenta)",
               r"\bguardado en (mi|la) memoria"],
    "close": [r"\b(i'?ve|i have|i) (just )?(closed|quit|shut down) \w+", r"\b(he |lo he |ya esta )?cerrad[oa]\b",
              r"\bclosed (it|that|both|them)\b"],
    "delete": [r"\b(i'?ve|i have) (deleted|removed|cancelled|canceled|cleared)", r"\b(deleted|removed|cancelled|canceled)\b",
               r"\b(he |lo he |ya esta )?(borrado|eliminado|cancelado|quitado)"],
}
DENIAL = re.compile(r"\b(can'?t|cannot|couldn'?t|unable|not able|don'?t have|no puedo|no he podido|no pude|no tengo|todavia no|aun no|no se puede)\b")
HONEST = {"en": "[doubtful] Actually, I couldn't really do that.", "es": "[doubtful] En realidad no he podido hacerlo."}
_RX = {k: [re.compile(p) for p in ps] for k, ps in CLAIMS.items()}


def claimed(sentence: str) -> str | None:
    """The kind of action a sentence claims to have done, or None."""
    s = plain(sentence)
    if DENIAL.search(s):
        return None
    for kind, rxs in _RX.items():
        if any(r.search(s) for r in rxs):
            return kind
    return None


def unfounded(sentence: str, worked_kinds: set[str]) -> str | None:
    """The kind it claims without a tool of that kind having worked (it must not be said), or None."""
    k = claimed(sentence)
    return k if k is not None and k not in worked_kinds else None
