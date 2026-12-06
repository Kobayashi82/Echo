"""Running tools: which are on, checking the model's arguments, asking before risky ones, the activity and undo.

The model only ever *asks* for a tool; this decides whether and how it runs."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field

from . import Result, Tool
from .builtin import TOOLS
from .chooser import Chooser

LOG = logging.getLogger("echo")
UNDO_WITHIN = 30 * 60          # «deshaz eso» reaches this far back
FIND_TOOLS = {"type": "function", "function": {
    "name": "find_tools",
    "description": "Looks for more of your tools when none of those at hand fits what the user asks. Describe the action in a few words.",
    "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}


@dataclass
class Done:
    tool: str
    ok: bool
    text: str
    at: float = field(default_factory=time.time)


class Ctx:
    """What a tool may use."""
    def __init__(self, core):
        self.core = core

    @property
    def cfg(self):
        return self.core.cfg

    @property
    def timers(self):
        return self.core.timers

    @property
    def notes(self):
        return self.core.notes

    @property
    def memory(self):
        return self.core.brain.memory

    @property
    def meaning(self):
        return self.core.brain.meaning


# the user asks for a search in so many words
SEARCH_ASKED = re.compile(r"\b(b[uú]sca(me|lo|la|r)?|googlea|search( for)?|look (it )?up|google it)\b|\b(en|por) (internet|la web|google)\b"
                          r"|\bon (the )?(internet|web)\b|\bonline\b", re.I)


class Toolbox:
    def __init__(self, core):
        self.core = core
        self.ctx = Ctx(core)
        self.chooser = Chooser(core.brain.meaning)
        self.undo_stack: list[tuple[float, str, str, object]] = []      # (when, tool, what it did, undo callable)
        self.recent: list[str] = []                                     # tools used in the last exchange
        self.turn_done: list[Done] = []                                 # what tools did in this turn

    # ---------- which ----------
    @property
    def tcfg(self) -> dict:
        return self.core.cfg.get("tools", {})

    def all(self) -> list[Tool]:
        """Her own tools, the user's JSON ones (custom.py, data/tools), MCP servers' (mcp.py), then K-Desktop's
        commands and events (kdesktop.py), which change with what is set up there."""
        kd, custom, mcp = (getattr(self.core, k, None) for k in ("kdesktop", "custom", "mcp"))
        if custom:
            custom.refresh()
        return TOOLS + (custom.tools if custom else []) + (mcp.tools if mcp else []) + (kd.tools if kd else [])

    def enabled(self) -> list[Tool]:
        if not self.tcfg.get("enabled", True):
            return []
        off = set(self.tcfg.get("disabled", []))
        return [t for t in self.all() if t.name not in off]

    def get(self, name: str) -> Tool | None:
        return next((t for t in self.enabled() if t.name == name), None)

    def risk(self, tool: Tool) -> str:
        own = self.tcfg.get("risk", {}).get(tool.name)
        if own:
            return own
        # K-Desktop's commands are the user's own: they run without asking, unless Ajustes › Conexiones says to ask
        if tool.kind == "kdesktop":
            return "once" if self.core.cfg.get("kdesktop", {}).get("ask") else "safe"
        return tool.risk

    def warm(self):
        self.chooser.warm(TOOLS)

    def choose(self, said: str) -> list[Tool]:
        chosen = self.chooser.choose(said, self.enabled(), self.recent)
        # «busca…», «search…», «en internet»: asked in so many words, the search is always at hand (by meaning alone
        # «busca cuándo nació Joaquín Sabina» fell just under the floor and she answered from memory)
        web = self.get("web_search")
        if SEARCH_ASKED.search(said or "") and web in self.enabled() and web not in chosen:
            chosen.insert(0, web)
            LOG.info("tools: a search was asked for: web_search added")
        return chosen

    def web_tools(self) -> list[Tool]:
        """The search and the page reader, if they are on: for when she says she doesn't have some information."""
        on = self.enabled()
        return [t for t in (self.get("web_search"), self.get("read_page")) if t is not None and t in on]

    # ---------- a turn ----------
    def start_turn(self):
        self.turn_done = []

    def end_turn(self):
        used = [d.tool for d in self.turn_done]
        if used:
            self.recent = list(dict.fromkeys(used))[-3:]
        else:
            self.recent = []

    # ---------- arguments ----------
    @staticmethod
    def check_args(tool: Tool, raw) -> tuple[dict | None, str | None]:
        """The model's arguments, checked against the schema: (args, None) or (None, what is wrong, for the model)."""
        if isinstance(raw, str):
            try:
                raw = json.loads(raw or "{}")
            except ValueError:
                return None, "The arguments are not valid JSON."
        args = dict(raw or {})
        for k in tool.required:
            if args.get(k) in (None, ""):
                return None, f"Missing argument '{k}'."
        for k, spec in tool.params.items():
            if k not in args:
                if "default" in spec:
                    args[k] = spec["default"]
                continue
            v = args[k]
            t = spec.get("type")
            try:
                if t == "number":
                    args[k] = float(v)
                elif t == "integer":
                    args[k] = int(float(v))
                elif t == "string":
                    args[k] = str(v)
            except (TypeError, ValueError):
                return None, f"'{k}' must be a {t}."
            if "enum" in spec and args[k] not in spec["enum"]:
                return None, f"'{k}' must be one of {spec['enum']}."
        return {k: v for k, v in args.items() if k in tool.params}, None

    # ---------- running ----------
    async def run(self, name: str, raw_args, via: str = "ai") -> str:
        """Runs a tool the model (or a fixed phrase) asked for; returns what the model is told."""
        tool = self.get(name)
        if tool is None:
            return f"There is no tool '{name}' available now."
        args, problem = self.check_args(tool, raw_args)
        if problem:
            LOG.info("tool %s: bad arguments %r: %s", name, raw_args, problem)
            return f"Error: {problem} Call {name} again with valid arguments."
        if tool.name == "web_search" and self._searched_like(args.get("query", "")):
            return ("You already searched for that. Answer with the results you have, or call read_page on the most "
                    "promising link; if they don't say it, tell the user you couldn't find it.")
        risk = self.risk(tool)
        if risk != "safe" and not (risk == "once" and name in self.tcfg.get("approved", [])):
            answer = await self.core.confirm(tool, args)
            if answer == "no":
                self.turn_done.append(Done(name, False, "declined"))
                return "The user said no: it was not done."
            if answer == "always":
                approved = sorted(set(self.tcfg.get("approved", [])) | {name})
                self.core.patch_config({"tools": {"approved": approved}})
            if answer is None:
                return "The user didn't answer: it was not done."
        t0 = time.perf_counter()
        loop = asyncio.get_running_loop()
        # the screens show what she is doing (a bubble with its icon: searching, the weather, a note…)
        await self.core.send({"type": "doing", "what": tool.topic, "tool": name})
        try:
            res: Result = await asyncio.wait_for(loop.run_in_executor(self.core.cpu_pool, tool.run, args, self.ctx), tool.timeout)
        except asyncio.TimeoutError:
            res = Result(False, f"It took too long (over {tool.timeout:.0f} s).")
        except Exception as e:
            LOG.exception("tool %s failed", name)
            res = Result(False, f"It failed: {e}")
        finally:
            await self.core.send({"type": "doing", "what": None})
        ms = round(1000 * (time.perf_counter() - t0))
        LOG.info("tool %s %s (%d ms, %s): %s", name, json.dumps(args, ensure_ascii=False), ms, "ok" if res.ok else "FAILED", res.text[:300])
        done = Done(name, res.ok, res.text)
        done.query = args.get("query", "") if name == "web_search" else ""
        self.turn_done.append(done)
        from ..brain import activity
        # what a person wants to read: for a lookup, what was looked up; for an action, what it did
        shown = ", ".join(str(v) for v in args.values() if v not in ("", None, 0)) if tool.reads_only and res.ok else res.text
        activity("tool", name, text=shown[:200], via=via, ok=res.ok, args=args, undoable=res.undo is not None)
        if res.undo is not None:
            self.undo_stack.append((time.time(), name, res.text, res.undo))
            del self.undo_stack[:-20]
        await self.core.send({"type": "memories_changed"})          # Ajustes › Actividad refreshes
        await self.core.send({"type": "timers", "items": self.core.timers.pending()})
        return res.text if res.ok else "Error: " + res.text

    def _searched_like(self, query: str) -> bool:
        from ..memory import keywords
        mine = keywords(query)
        for d in self.turn_done:
            if d.tool == "web_search" and d.ok:
                prev = keywords(d.query) if getattr(d, "query", "") else set()
                if prev and len(mine & prev) >= max(1, len(mine) // 2):
                    return True
        return False

    async def undo(self) -> str | None:
        """«Deshaz eso»: takes back the last thing that can be, if recent. What was undone (for her to say), or None."""
        while self.undo_stack:
            when, name, what, fn = self.undo_stack.pop()
            if time.time() - when > UNDO_WITHIN:
                return None
            try:
                said = await asyncio.get_running_loop().run_in_executor(self.core.cpu_pool, fn)
            except Exception as e:
                return f"Tried to undo {name} but it failed: {e}"
            from ..brain import activity
            activity("tool", "undo", text=f"{name}: {said}", via="rule", ok=True)
            self.turn_done.append(Done(name, True, said))
            return f"Undone ({name}: {what}) -> {said}"
        return None

    # ---------- the schemas the model sees ----------
    def schemas(self, tools: list[Tool]) -> list[dict]:
        out = [t.schema() for t in tools]
        if len(self.enabled()) > len(tools):
            out.append(FIND_TOOLS)
        return out

    def find(self, query: str, at_hand: list[Tool]) -> list[Tool]:
        names = {t.name for t in at_hand}
        return self.chooser.search(query, [t for t in self.enabled() if t.name not in names])
