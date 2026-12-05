"""K-Desktop through its web API (the one its phone app uses): Echo pairs like a device and then runs its commands and
fires its events by name. Each command and each event («llamada desde fuera») becomes one of her tools, so the chooser
finds them by meaning and each one has its own switch and «shall I?» in Ajustes › Herramientas.

The token is a secret (vault.py). K-Desktop's event stream says when its commands change: the tools follow at once.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import unicodedata

import httpx

from . import vault
from .tools import Result, Tool

LOG = logging.getLogger("echo")
SECRET = "kdesktop.token"
HEAD = {"X-KD": "1"}            # K-Desktop wants it on every request that changes something


def _slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:40] or "x"


def pairing_code(text: str) -> str:
    """The code, also from the link of the QR (…#pair=CODE)."""
    m = re.search(r"[#&?]pair=([A-Za-z0-9-]+)", text or "")
    return (m.group(1) if m else text or "").strip()


class KDesktop:
    def __init__(self, core):
        self.core = core
        self.tools: list[Tool] = []
        self.state = {"paired": vault.has(SECRET), "reachable": None, "machine": None, "commands": 0, "events": 0, "error": None}
        self._watch: asyncio.Task | None = None

    # ---------- settings ----------
    @property
    def cfg(self) -> dict:
        return self.core.cfg["kdesktop"]

    @property
    def url(self) -> str:
        return (self.cfg.get("url") or "http://localhost:2502").rstrip("/")

    def _auth(self) -> dict:
        token = vault.get(SECRET)
        return {**HEAD, "Authorization": f"Bearer {token}"} if token else dict(HEAD)

    # ---------- pairing ----------
    async def pair(self, text: str) -> str | None:
        """Pairs with a code from K-Desktop (Ajustes › App web › Emparejar un dispositivo). None, or what went wrong."""
        code = pairing_code(text)
        if not code:
            return "empty"
        name = self.core.cfg["avatar"].get("name") or "Echo"
        try:
            async with httpx.AsyncClient(timeout=8) as c:
                r = await c.post(f"{self.url}/api/pair", headers=HEAD, json={"code": code, "name": name})
        except httpx.HTTPError:
            return "unreachable"
        if r.status_code != 200 or "token" not in r.json():
            return "badCode"
        vault.put(SECRET, r.json()["token"])
        LOG.info("kdesktop: paired as %r", name)
        self.state.update(paired=True, error=None)
        await self.refresh()
        return None

    async def unpair(self):
        """Forgets the token here and revokes it in K-Desktop."""
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                await c.post(f"{self.url}/api/logout", headers=self._auth())
        except httpx.HTTPError:
            pass
        vault.remove(SECRET)
        self.state.update(paired=False, machine=None, commands=0, events=0, error=None)
        await self._set_tools([])

    # ---------- the catalog ----------
    async def refresh(self):
        """Reads K-Desktop's commands and events and makes them tools."""
        if not self.cfg.get("enabled", True) or not vault.has(SECRET):
            self.state.update(paired=vault.has(SECRET), reachable=None)
            await self._set_tools([])
            return
        try:
            async with httpx.AsyncClient(timeout=8) as c:
                r = await c.get(f"{self.url}/api/catalog", headers=self._auth())
        except httpx.HTTPError:
            self.state.update(reachable=False, error="unreachable")
            await self.announce()
            return                          # keep the tools she had: it may come back
        if r.status_code == 401:            # revoked in K-Desktop
            vault.remove(SECRET)
            self.state.update(paired=False, reachable=True, machine=None, commands=0, events=0, error="revoked")
            await self._set_tools([])
            return
        cat = r.json()
        commands = [c for c in cat.get("commands", []) if self.cfg.get("hidden") or not c.get("hidden")]
        events = cat.get("events") or []
        self.state.update(paired=True, reachable=True, machine=cat.get("machine"), commands=len(commands), events=len(events), error=None)
        await self._set_tools(self._build(commands, events))

    def _build(self, commands: list[dict], events: list[dict]) -> list[Tool]:
        tools, used = [], set()

        def name_for(prefix, label):
            n = f"{prefix}_{_slug(label)}"
            while n in used:
                n += "_2"
            used.add(n)
            return n
        for c in commands:
            label, summary = c["name"], (c.get("summary") or "").strip()
            tools.append(Tool(
                name_for("kd", label), "kdesktop", {"es": label, "en": label},
                f"Runs the user's K-Desktop command «{label}»" + (f" (what it does: {summary})" if summary else "") + ".",
                [label] + ([summary] if summary and len(summary) < 80 else []),
                self._runner("run", c["id"], label), risk="once", kind="kdesktop", timeout=15))
        for e in events:
            label = e["name"]
            tools.append(Tool(
                name_for("kde", label), "kdesktop", {"es": label, "en": label},
                f"Fires the user's K-Desktop event «{label}».", [label],
                self._runner("event", label, label), risk="once", kind="kdesktop", timeout=15))
        return tools

    def _runner(self, what: str, key: str, label: str):
        def run(args, ctx) -> Result:
            body = {"id": key} if what == "run" else {"name": key}
            try:
                r = httpx.post(f"{self.url}/api/{what}", headers=self._auth(), json=body, timeout=12)
            except httpx.HTTPError:
                return Result(False, "K-Desktop is not answering.")
            if r.status_code == 401:
                return Result(False, "Echo is no longer paired with K-Desktop.")
            data = r.json() if r.content else {}
            if what == "event":
                return Result(True, f"Fired the K-Desktop event «{label}».") if data.get("fired") else Result(False, f"No enabled K-Desktop event is called «{label}».")
            msgs = " ".join(m for m in data.get("messages") or [] if m)
            status = data.get("status")
            if status in ("ok", "warning"):
                return Result(True, f"K-Desktop ran «{label}»." + (f" It said: {msgs}" if msgs else ""))
            if status == "running":
                return Result(True, f"K-Desktop started «{label}»; it is still running.")
            return Result(False, f"K-Desktop could not run «{label}»" + (f": {msgs}" if msgs else f" ({data.get('error', 'error')})."))
        return run

    async def _set_tools(self, tools: list[Tool]):
        before = [(t.name, t.description) for t in self.tools]
        self.tools = tools
        if before != [(t.name, t.description) for t in tools]:
            LOG.info("kdesktop: %d tools (%s)", len(tools), self.state.get("machine"))
            loop = asyncio.get_running_loop()
            loop.run_in_executor(self.core.cpu_pool, self.core.toolbox.chooser.warm, tools)    # their phrases to vectors
            await self.core.send({"type": "tools", "items": self.core._tools_info()})
        await self.announce()

    async def announce(self):
        await self.core.send({"type": "kdesktop", **self.state, "url": self.url})

    # ---------- watching for changes ----------
    def start(self, again: bool = False):
        """Starts watching; again: its settings changed, so the running watch stops and a new one reads at once
        (a cancelled task isn't done until the loop gets to it: it can't be waited for here)."""
        if again and self._watch and not self._watch.done():
            self._watch.cancel()
        elif self._watch and not self._watch.done():
            return
        self._watch = asyncio.create_task(self._watch_loop())

    async def _watch_loop(self):
        """K-Desktop's event stream: «catalog» when its commands or events change. Reconnects by itself."""
        while True:
            await self.refresh()
            if not (self.cfg.get("enabled", True) and vault.has(SECRET) and self.state.get("reachable")):
                await asyncio.sleep(30)
                continue
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(10, read=90)) as c:
                    async with c.stream("GET", f"{self.url}/api/events", headers=self._auth()) as r:
                        if r.status_code != 200:
                            await asyncio.sleep(30)
                            continue
                        event = None
                        async for line in r.aiter_lines():
                            if line.startswith("event:"):
                                event = line[6:].strip()
                            elif line == "" and event:
                                if event == "catalog":
                                    LOG.info("kdesktop: its commands changed")
                                    await self.refresh()
                                event = None
            except (httpx.HTTPError, json.JSONDecodeError):
                pass
            await asyncio.sleep(5)
