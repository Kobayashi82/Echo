"""Her face for each sentence: the model's emotion tag, corrected where the sentence itself says otherwise.

Measured on 300 of her replies (2026-12-06): half the sentences came [neutral], also apologies (15 of 24 «sorry»), every
exclamation («Sounds good!», «Your timer has gone off!») and thanks; [sad] almost never; [teasing] on plain facts and
apologies; and a tag carried over from the sentence before («[surprised] Found it!» after «make a surprised face»).
The model's choice is kept unless the words are clear about it: an apology is sad, «could you clarify» doubts, thanks
and good news are happy, «oh!»/«wow» surprise, a failure is a little sad, a laugh is happy. [thinking] needs words of
thinking aloud («hmm», «let me see», «maybe», «creo que»), else it is neutral. Spanish and English.
"""
from __future__ import annotations

import re

from .memory import plain

# what the sentence says → the face it needs (first match wins; plain text: lower case, no accents)
RULES = [
    # a question asking what the user meant: doubt, even with a «sorry» in front
    ("doubtful", r"\b(could|can) you (clarify|explain|repeat|tell me what)|\b(give me|need|with) (a bit |a little |some )?more (context|details?)\b"
                 r"|\bnot (quite |really |entirely )?sure what you ?(mean|'?re referring)|\bmas (contexto|detalles)\b|\bwhat do you mean|\bdid you mean|\bnot sure what you mean"
                 r"|\bque quieres decir\b.*\?|\bme lo (puedes|podrias) (aclarar|repetir|explicar)|\bno se (muy bien )?a que te refieres|\bte refieres a\b.*\?"),
    # an apology, regret, sympathy
    ("sad", r"\b(i'?m|i am) (so |really |truly |very )?sorry\b|\bsorry (about|for)\b|\bi apologi[sz]e|\bmy (mistake|bad|fault)\b"
            r"|\blo siento\b|\bperdon(a|ame)?\b|\bdisculpa(me)?\b|\bmi culpa\b|\bme he equivocado\b|\blo lamento\b"
            r"|\bthat'?s (too bad|a shame|sad)\b|\bque pena\b|\boh no\b"),
    # it didn't work, she couldn't
    ("sad", r"\b(i )?(couldn'?t|could not|wasn'?t able to|failed to)\b|\bno he podido\b|\bno (lo )?he conseguido\b|\bno funciono\b"),
    # thanks, good news, something done
    ("happy", r"\bthank(s| you)\b|\bgracias\b|\b(so |really )?(happy|glad) (for|to|that)\b|\bcongrat|\bfelicidades\b|\benhorabuena\b|\bme alegro\b|\b(great|awesome|perfect|wonderful|nice|lovely|sounds good|good to hear|well done|all set|all clean)\b"
              r"|\b(genial|perfecto|estupendo|fenomenal|que bien|me alegro|me encanta|me ha gustado)\b|<(laugh|giggle|chuckle)>"),
    # surprise
    ("surprised", r"^(oh|wow|whoa|really|no way|vaya|anda|hala|en serio|ostras)\b|\b(has gone off|is done|time'?s up)\b|\bha sonado\b|\bya (es la hora|ha terminado)\b"),
]
_RULES = [(e, re.compile(rx)) for e, rx in RULES]

# [thinking] only where she thinks aloud: the model also put it on a whole story or a plain answer (2026-12-10: every
# sentence of a dragon story came [thinking], her face violet throughout). Without words for it, it is neutral.
THINKING = re.compile(
    r"\b(hmm+|mm+|let me (think|see|check)|i wonder|not (quite |really |entirely |too )?sure|maybe|perhaps|probably|i (think|guess|suppose|believe)"
    r"|it depends|depends on|good question|tricky|hard to say|thinking about|on the other hand|if i remember|i'?d say"
    r"|a ver|dejame (pensar|ver)|me pregunto|no (lo )?se|no estoy segur[oa]|quizas?|tal vez|puede que|supongo|creo que|igual"
    r"|depende|buena pregunta|dificil de decir|pensandolo|por otro lado|si no recuerdo mal|diria que)\b|\.\.\.")


def refine(emo: str, sentence: str, tagged: bool) -> str:
    """The face for this sentence. tagged: the model wrote a tag for it (else emo is the one carried from before)."""
    s = plain(sentence).strip()
    if emo == "thinking" and not THINKING.search(s):
        emo = "neutral"                             # a plain sentence: her own face, the words below may still change it
    for want, rx in _RULES:
        if not rx.search(s):
            continue
        if want == "sad" and emo in ("sad", "tender") and rx is _RULES[1][1]:
            return emo                              # sympathy may be tender: kept
        if emo == "neutral" or not tagged or (emo == "teasing" and want in ("sad", "doubtful")) or (emo == "happy" and want == "sad"):
            return want
        return emo
    # carried over without words for it: a plain fact or answer is neutral, not the last sentence's surprise or tease
    if not tagged and emo in ("surprised", "excited", "teasing", "angry") and not s.endswith("!"):
        return "neutral"
    return emo
