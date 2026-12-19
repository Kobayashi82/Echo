"""Echo and the GPU turns that K-Lab gives (port 8095; it was K-Lab, and the client file keeps its name).

- While she listens, thinks or talks, Echo holds an «immediate» turn (her model + Libra): it never waits; whatever runs
  in the background (a Radio Slop song) is cut to make room. Back at rest she lets it go.
- Libra is in K-Lab's voice service («voz»), which serves one program at a time: her turn cuts Radio Slop's voice too. It
  stays loaded between turns (so a pause doesn't cost a reload), and K-Lab frees it if something else needs the room.
- Her model is shared: freeing it goes through K-Lab, which leaves it alone if somebody else is using it.
- A game or the manual pause: no turn. She says so on the screen instead of using the GPU.
- K-Lab not running: everything as before (the turn is granted at once, nothing is asked).
"""

from __future__ import annotations

import asyncio
import logging

from . import gpuswap_cliente as gs

LOG = logging.getLogger("echo.gpu")
CLIENT = "echo"


def model_resource(model: str) -> str:
    """K-Lab's name for her model: «qwen4» for the Strata entry (since 2026-12-09), «bonsai» for the others."""
    return "qwen4" if "qwen4" in (model or "").lower() else "bonsai"


class Gpu:
    def __init__(self, core):
        self.core = core
        self.url = core.cfg.get("gpuswap", {}).get("url", gs.URL)
        self.turn: gs.Turno | None = None
        self._lock = asyncio.Lock()
        self._watch: asyncio.Task | None = None

    def llm_resource(self) -> str:
        return model_resource(self.core.cfg.get("llm", {}).get("model", ""))

    # ---------- the turn ----------
    async def take(self) -> str | None:
        """Holds the turn (or gets it). None when she can go on; else why not: «juego» or «pausa»."""
        async with self._lock:
            if self.turn is not None and not self.turn.cancelado():
                return None
            try:
                t = await asyncio.to_thread(gs.pedir, CLIENT, [self.llm_resource(), "voz"], "inmediata", 30, url=self.url)
            except gs.Denegado as e:
                LOG.info("gpu: no turn (%s)", e.motivo)
                return e.motivo
            self.turn = t
            if not t.sin_gpuswap:
                LOG.info("gpu: turn %s", t.id)
                self._watch = asyncio.create_task(self._watch_turn(t))
            return None

    def want(self):
        """She is getting busy (listening): ask for the turn now, without waiting for it."""
        if self.turn is None or self.turn.cancelado():
            asyncio.create_task(self.take())

    async def release(self):
        async with self._lock:
            t, self.turn = self.turn, None
        if t is not None and not t.sin_gpuswap:
            await asyncio.to_thread(gs.soltar, t)
            LOG.info("gpu: turn %s released", t.id)

    async def _watch_turn(self, t: gs.Turno):
        """A game started or the pause was switched on while she was busy: she stops and frees the GPU."""
        while self.turn is t:
            if t.cancelado():
                LOG.info("gpu: turn cut (%s)", t.motivo)
                await self.core.gpu_lost(t.motivo or "")
                return
            await asyncio.sleep(0.2)

    # ---------- her model ----------
    async def free_llm(self) -> bool | None:
        """Frees her (shared) model through K-Lab. None when K-Lab isn't running."""
        done = await asyncio.to_thread(gs.liberar, [self.llm_resource()], url=self.url)
        if done is None:
            return None
        LOG.info("gpu: free her model: %s", done or "nothing freed (not loaded, or another program is using it)")
        return bool(done)
