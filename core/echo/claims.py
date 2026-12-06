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
             r"\b(he|te he) (abierto|lanzado|arrancado)", r"\b(abierto|abriendo)\b.*\b(ya|listo|para ti)", r"\bya (esta|tienes) abiert",
             r"\bi'?ll (open|launch|start|run) (it|that|the|your|\w+)\b.*\b(now|for you|right away)\b", r"\b(i'?ve|i have) (just )?run the\b",
             r"\b(te lo|te la|lo|la) abro\b", r"\bvoy a abrir\b.*\b(ahora|ya)\b"],
    "volume": [r"\b(turned|turning|put) (the volume|it) (up|down)", r"\bvolume (is )?(now )?(at|up|down|set)", r"^(?!.*\b(mic|microphone|micro|microfono)\b).*\b(un)?muted\b",
               r"\b(he |ya )?(subido|bajado|silenciado) (el volumen|el sonido)", r"\bvolumen (al|subido|bajado|puesto)"],
    "media": [r"\b(i'?ve|i have|i) (just )?(paused|resumed|skipped|stopped)\b", r"\bskipped to the next",
              r"\b(i'?ve|i have) (started|put on) (the |your )?(music|song|track|video|playing)",
              r"\b(he|lo he|la he|te he) (pausado|reanudado|parado|saltado|puesto)\b",
              r"\bsiguiente cancion (puesta|ya)",
              r"\b(i'?ve|i have|i) (just )?sent (the |a )?(play|pause|stop|next|previous|playback)\b", r"\b(it'?s|it is|now) playing\b",
              r"\bi'?ll (play|pause|resume|skip|start) (it|that|the music|some music|\w+ for you)", r"\b(he|te he|ya he) (enviado|mandado)\b.*\b(play|reproduc|pausa)",
              r"\b(ya )?(esta|estara) sonando\b"],
    "memory": [r"\bi'?ll remember (that|it)\b", r"\b(saved|stored) (it |that )?(in|to) my memory", r"\blo (recordare|tendre en cuenta)",
               r"\bguardado en (mi|la) memoria"],
    "close": [r"\b(i'?ve|i have|i) (just )?(closed|quit|shut down) \w+", r"\b(he|lo he|la he|te he) cerrad[oa]\b",
              r"\b(i'?ve |i have )?closed (it|that|both|them)\b"],
    "capture": [r"\b(i'?ve|i have|i) (just )?(taken|took|saved) (a |the |your )?screenshot", r"\bscreenshot (is |has been )?(saved|taken|done)",
                r"\b(he|te he) (hecho|sacado|guardado) (una |la )?(captura|pantallazo)", r"\b(captura|pantallazo) (hecha|hecho|guardada|guardado|lista|listo)"],
    "lock": [r"\b(i'?ve|i have|i) (just )?locked\b", r"\b(pc|computer|screen) (is )?(now )?locked", r"\b(he|lo he|te he) bloqueado\b",
             r"\b(ordenador|pc|equipo|pantalla) bloquead[oa]"],
    "clipboard": [r"\b(i'?ve|i have|i) (just )?copied\b.*\bclipboard", r"\b(copied|is) (it |that )?(to|on) (the |your )?clipboard",
                  r"\b(lo he|te lo he|he) copiado\b", r"\b(copiado|copiada) (al|en el) portapapeles"],
    "edit": [r"\b(i'?ve|i have|i) (just )?(corrected|fixed|replaced|translated|rewritten|rewrote|improved)\b.*\b(text|selection|it|paragraph)",
             r"\b(he|lo he|te lo he|la he) (corregido|traducido|cambiado|reemplazado|mejorado|sustituido)\b"],
    "lookup": [r"\b(i'?ve|i have|i) (just )?(checked|looked( it)? up|looked (at|in|into)|searched|verified)\b",
               r"\b(he|lo he|la he|te he|ya he) (mirado|comprobado|revisado|buscado|consultado)\b"],
    "delete": [r"\b(i'?ve|i have|i) (just )?(deleted|removed|cancelled|canceled|cleared)\b",
               r"\b(he|lo he|la he|te he|los he|las he) (borrado|eliminado|cancelado|quitado)\b"],
}
DENIAL = re.compile(r"\b(can'?t|cannot|couldn'?t|unable|not able|don'?t have|no puedo|no he podido|no pude|no tengo|todavia no|aun no|no se puede)\b")
# «I don't have a tool for that»: said when she does have one (the model talked itself out of it, or read it in the
# conversation): not said when tools were at hand, and never kept in the conversation (it would believe it next time)
NO_ABILITY = re.compile(
    r"\b(i (don'?t|do not) have (a |the |any )?(tool|ability|way|access|function|feature|option)s?\b"
    r"|i'?m (not able|unable) to (control|play|pause|open|close|run|change|send)"
    r"|i (can'?t|cannot) (control|play|pause|open|close|run|change|send|access)\b"
    r"|i (don'?t|do not) have (any |the |that |real.time |current |specific |up.to.date )*(information|info|data|details)\b"
    r"|no tengo (una |la |ninguna )?(herramienta|forma|manera|capacidad|acceso|funcion)"
    r"|no tengo (esa |la |ninguna |informacion |datos )*(informacion|datos)\b"
    r"|no (puedo|soy capaz de) (controlar|poner|pausar|abrir|cerrar|ejecutar|cambiar|enviar|mandar))")


# her own «that didn't work» lines (HONEST here, NOTHING in turn.py)
GAVE_UP = re.compile(r"(actually, i couldn'?t really do that|i couldn'?t get that done this time|en realidad no he podido hacerlo|"
                     r"esta vez no he podido conseguirlo)")


def no_ability(sentence: str) -> bool:
    return bool(NO_ABILITY.search(plain(sentence)))


def for_history(reply: list[str], lang: str) -> str:
    """What she said, as the conversation keeps it: without «I can't do that» lines that would teach her she can't."""
    kept = [s for s in reply if not no_ability(s) and not GAVE_UP.search(plain(s))]
    return " ".join(kept) or "[neutral] …"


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
