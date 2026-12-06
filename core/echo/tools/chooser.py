"""Which tools reach the model for an order (K-Desktop's ToolChooser): a local model chooses well among a few and badly
among many, and every tool costs instructions. Each tool's example phrases become vectors once (cached on disk); the
order is compared with them and the closest LEAST..MOST tools are offered, leaving out those clearly behind the best.
When nothing is close (small talk), none is offered: no extra context at all. The tools used in the last exchange are
always offered too («¿y cuánto le queda?»)."""
from __future__ import annotations

import logging


from . import Tool

LOG = logging.getLogger("echo")
MOST = 5            # at most this many by meaning
LEAST = 2           # at least this many when something is close at all
SPREAD = 0.08       # beyond LEAST, only those this close to the best
CLEAR, CLEAR_GAP = 0.86, 0.15   # beyond doubt: «sube el volumen» 0.95 vs 0.66, «cuánto le queda al temporizador» 0.99 vs 0.76
FLOOR = 0.62        # the best example must be at least this close, or no tool is offered (calibrated: small talk < 0.6)
NAMED_ONLY = 0.8    # a K-Desktop command (its example is just its name) by meaning alone only this close: below, its
                    # name must be in what was said («De Eurogamer» offered «Epic Games»; «what team…» offered «Equipo»)


class Chooser:
    def __init__(self, meaning):
        self.meaning = meaning
        self.last: list = []

    def warm(self, tools: list[Tool]):
        """Example phrases to vectors ahead (cached on disk: only new ones cost anything)."""
        phrases = [p for t in tools for p in t.examples]
        if phrases:
            self.meaning.embed(phrases, "similar")

    def scores(self, said: str, tools: list[Tool]) -> list[tuple[float, Tool, str]]:
        """Each tool's closest example to what was said: (similarity, tool, example), best first."""
        if not tools:
            return []
        phrases, owners = [], []
        for t in tools:
            for p in t.examples or [t.description]:
                phrases.append(p); owners.append(t)
        sims = self.meaning.similarity(said, phrases, "similar")
        best: dict[str, tuple[float, Tool, str]] = {}
        for s, t, p in zip(sims, owners, phrases):
            if t.name not in best or s > best[t.name][0]:
                best[t.name] = (float(s), t, p)
        return sorted(best.values(), key=lambda x: -x[0])

    def clear(self) -> bool:
        """The last order asked for its best tool beyond doubt (its example almost said, far ahead of the rest):
        no need to ask the model whether a tool fits."""
        r = self.last
        return len(r) >= 2 and r[0][0] >= CLEAR and r[0][0] - r[1][0] >= CLEAR_GAP

    def choose(self, said: str, tools: list[Tool], recent: list[str] | None = None) -> list[Tool]:
        ranked = [r for r in self.scores(said, tools) if r[1].kind != "kdesktop" or r[0] >= NAMED_ONLY or named(said, r[1])]
        self.last = ranked
        chosen: list[Tool] = []
        if ranked and ranked[0][0] >= FLOOR:
            top = ranked[0][0]
            for i, (s, t, _) in enumerate(ranked[:MOST]):
                if i < LEAST or s >= top - SPREAD:
                    chosen.append(t)
        names = {t.name for t in chosen}
        for name in recent or []:
            t = next((x for x in tools if x.name == name), None)
            if t and t.name not in names:
                chosen.append(t); names.add(t.name)
        LOG.info("tools: %s (best %s)", [t.name for t in chosen],
                 [(round(s, 2), t.name) for s, t, _ in ranked[:4]])
        return chosen

    def search(self, query: str, tools: list[Tool], most: int = 4) -> list[Tool]:
        """find_tools: what the model looks for, among those not at hand."""
        ranked = self.scores(query, tools)
        return [t for s, t, _ in ranked[:most] if s >= FLOOR - 0.07]


def named(said: str, tool: Tool) -> bool:
    """The command's name is in what was said: its words (3+ letters), also by how they sound («abre el ain»)."""
    import re
    from ..sounds import alike, plain
    label = tool.title.get("es") or tool.name
    heard = re.findall(r"[a-z0-9]+", plain(said))
    words = [w for w in re.findall(r"[a-z0-9]+", plain(label)) if len(w) >= 3]
    if not words:
        return plain(label).strip() in plain(said)
    return all(any(h == w or (len(h) >= 3 and alike(h, w) >= 0.78) for h in heard) for w in words[:2])
