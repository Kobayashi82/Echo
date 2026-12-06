"""MCP servers: their tools become hers (mcp_<server>_<tool>), chosen like any other by their sentences.

A server is a command (stdio: «npx -y @modelcontextprotocol/server-filesystem C:/…», «uvx mcp-server-time») or an
address (streamable HTTP). Config: cfg["mcp"]["servers"] = [{name, command, args, env, url, enabled}].

They don't run all the time: their tool list is kept in data/mcp_tools.json, so Echo starts without starting them;
a server starts when one of its tools is called (or the list is asked again) and stops after IDLE seconds unused.
Plain JSON-RPC 2.0, no SDK: initialize, tools/list (with pages), tools/call.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import Result, Tool, fail
from .. import store

LOG = logging.getLogger("echo")
CACHE = "mcp_tools.json"
IDLE = 300                  # seconds without use before a server is stopped
PROTOCOL = "2025-06-18"


def slug(s: str, n: int = 24) -> str:
    return (re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "x")[:n]


def signature(srv: dict) -> str:
    return json.dumps({k: srv.get(k) for k in ("command", "args", "env", "url")}, sort_keys=True)


class Server:
    """One MCP server: started on demand, stopped when idle."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.name = cfg["name"]
        self.proc = None
        self.lock = threading.Lock()
        self.pending: dict[int, dict] = {}
        self.next_id = 1
        self.used = 0.0
        self.session = None          # HTTP: Mcp-Session-Id
        self.error = None

    # ---------- transport ----------
    def _start(self):
        if self.cfg.get("url"):
            self._rpc("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                     "clientInfo": {"name": "Echo", "version": "1"}}, start=False)
            self._notify("notifications/initialized")
            return
        cmd = self.cfg.get("command", "").strip()
        exe = shutil.which(cmd) or cmd
        argv = [exe] + [str(a) for a in self.cfg.get("args", [])]
        if exe.lower().endswith((".cmd", ".bat")):        # npx, uvx installed as .cmd
            argv = ["cmd", "/c"] + argv
        from .custom import child_env              # without Echo's own Python settings (they break a uvx server)
        env = child_env({k: str(v) for k, v in (self.cfg.get("env") or {}).items()})
        self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.stderr = []
        threading.Thread(target=self._read, daemon=True, name=f"mcp-{self.name}").start()
        threading.Thread(target=self._read_err, daemon=True).start()
        self._rpc("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                 "clientInfo": {"name": "Echo", "version": "1"}}, start=False, timeout=60)
        self._notify("notifications/initialized")
        LOG.info("mcp %s: started", self.name)

    def _read(self):
        for raw in iter(self.proc.stdout.readline, b""):
            try:
                m = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            slot = self.pending.get(m.get("id")) if isinstance(m, dict) else None
            if slot is not None:
                slot["msg"] = m
                slot["ev"].set()

    def _read_err(self):
        for raw in iter(self.proc.stderr.readline, b""):
            self.stderr = (self.stderr + [raw.decode("utf-8", "replace").rstrip()])[-20:]

    def _notify(self, method: str, params: dict | None = None):
        msg = {"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})}
        if self.cfg.get("url"):
            self._post(msg)
        else:
            self.proc.stdin.write((json.dumps(msg) + "\n").encode()); self.proc.stdin.flush()

    def _post(self, msg: dict):
        import httpx
        headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
                   "MCP-Protocol-Version": PROTOCOL}
        headers.update({k: str(v) for k, v in (self.cfg.get("headers") or {}).items()})
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        r = httpx.post(self.cfg["url"], json=msg, headers=headers, timeout=60)
        self.session = r.headers.get("mcp-session-id") or self.session
        if "id" not in msg:
            return None
        r.raise_for_status()
        if r.headers.get("content-type", "").startswith("text/event-stream"):
            for line in r.text.splitlines():           # the answer is one of the events
                if line.startswith("data:"):
                    try:
                        m = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    if m.get("id") == msg["id"]:
                        return m
            return None
        return r.json()

    def _rpc(self, method: str, params: dict, start: bool = True, timeout: float = 60) -> dict:
        if start:
            self.ensure()
        rid = self.next_id; self.next_id += 1
        msg = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}
        if self.cfg.get("url"):
            m = self._post(msg)
        else:
            slot = {"ev": threading.Event(), "msg": None}
            self.pending[rid] = slot
            try:
                self.proc.stdin.write((json.dumps(msg) + "\n").encode()); self.proc.stdin.flush()
                if not slot["ev"].wait(timeout):
                    raise TimeoutError(f"{self.name} didn't answer {method}")
            finally:
                self.pending.pop(rid, None)
            m = slot["msg"]
        if m is None:
            raise RuntimeError(f"{self.name}: no answer to {method}")
        if "error" in m:
            raise RuntimeError(f"{self.name}: {m['error'].get('message', m['error'])}")
        self.used = time.time()
        return m.get("result") or {}

    def ensure(self):
        with self.lock:
            alive = self.cfg.get("url") and self.session is not None or (self.proc and self.proc.poll() is None)
            if not alive:
                self.stop()
                try:
                    self._start()
                except Exception as e:
                    err = " | ".join(getattr(self, "stderr", [])[-3:])
                    self.stop()
                    raise RuntimeError(f"{self.name} didn't start: {e}{' (' + err + ')' if err else ''}")
            self.used = time.time()

    def stop(self):
        if self.proc:
            try:
                self.proc.stdin.close()
                self.proc.terminate(); self.proc.wait(3)
            except Exception:
                try: self.proc.kill()
                except Exception: pass
            LOG.info("mcp %s: stopped", self.name)
        self.proc = None
        self.session = None

    # ---------- MCP ----------
    def list_tools(self) -> list[dict]:
        tools, cursor = [], None
        for _ in range(20):
            r = self._rpc("tools/list", {"cursor": cursor} if cursor else {})
            tools += r.get("tools", [])
            cursor = r.get("nextCursor")
            if not cursor:
                break
        return tools

    def call(self, tool: str, args: dict, timeout: float) -> tuple[bool, str]:
        r = self._rpc("tools/call", {"name": tool, "arguments": args}, timeout=timeout)
        parts = []
        for c in r.get("content", []):
            if c.get("type") == "text":
                parts.append(c.get("text", ""))
            elif c.get("type") == "resource":
                parts.append(str(c.get("resource", {}).get("text", ""))[:2000])
            else:
                parts.append(f"[{c.get('type')}]")
        if not parts and r.get("structuredContent") is not None:
            parts.append(json.dumps(r["structuredContent"], ensure_ascii=False))
        text = "\n".join(p for p in parts if p).strip()
        return not r.get("isError"), text[:3000]


class MCP:
    def __init__(self, core):
        self.core = core
        self.servers: dict[str, Server] = {}
        self.tools: list[Tool] = []
        self.state: dict[str, dict] = {}         # for Ajustes: per server, {tools, error, running}
        cache = {}
        try:
            cache = store.read_json(CACHE) or {}
        except Exception:
            pass
        self.cache = cache if isinstance(cache, dict) else {}
        self.sync()
        threading.Thread(target=self._idle_loop, daemon=True, name="mcp-idle").start()

    @property
    def configs(self) -> list[dict]:
        return [s for s in (self.core.cfg.get("mcp") or {}).get("servers", []) if s.get("name")]

    def sync(self, relist: bool = False):
        """The servers as the config says: their tools from the cache, listed again (in the background) when a
        server is new, changed, or `relist`."""
        want = {s["name"]: s for s in self.configs if s.get("enabled", True)}
        for name in list(self.servers):
            if name not in want or signature(self.servers[name].cfg) != signature(want[name]):
                self.servers.pop(name).stop()
        for name, cfg in want.items():
            self.servers.setdefault(name, Server(cfg))
        self._build()
        for name, cfg in want.items():
            c = self.cache.get(name)
            if relist or not c or c.get("sig") != signature(cfg):
                threading.Thread(target=self._relist, args=(name,), daemon=True).start()

    def _relist(self, name: str):
        srv = self.servers.get(name)
        if srv is None:
            return
        self.state[name] = {"listing": True}
        self._announce()
        try:
            tools = srv.list_tools()
            self.cache[name] = {"sig": signature(srv.cfg), "tools": tools, "t": time.time()}
            store.write_json(CACHE, self.cache)
            self.state[name] = {"tools": len(tools)}
            LOG.info("mcp %s: %d tools", name, len(tools))
        except Exception as e:
            LOG.warning("mcp %s: %s", name, e)
            self.state[name] = {"error": str(e)[:300]}
        self._build()
        self._announce()

    def _build(self):
        tools = []
        for name, srv in self.servers.items():
            c = self.cache.get(name)
            if not c or c.get("sig") != signature(srv.cfg):
                continue
            self.state.setdefault(name, {}).setdefault("tools", len(c["tools"]))
            for t in c["tools"]:
                tools.append(self._tool(srv, t))
        self.tools = tools
        try:
            self.core.toolbox.chooser.warm(tools)
        except Exception:
            pass

    def _tool(self, srv: Server, t: dict) -> Tool:
        schema = t.get("inputSchema") or {}
        req = set(schema.get("required") or [])
        params = {}
        for k, p in (schema.get("properties") or {}).items():
            spec = {kk: vv for kk, vv in p.items() if kk not in ("title", "$schema", "additionalProperties")} if isinstance(p, dict) else {}
            spec.setdefault("type", "string")
            if k not in req and "default" not in spec:
                spec["default"] = None
            params[k] = spec
        desc = (t.get("description") or t.get("title") or t["name"]).strip()
        title = t.get("title") or t["name"].replace("_", " ")
        first = re.split(r"(?<=[.!?])\s", desc)[0][:120]
        ann = t.get("annotations") or {}
        name = f"mcp_{slug(srv.name, 16)}_{slug(t['name'], 40)}"[:64]

        def run(args, ctx, srv=srv, tool=t["name"]):
            clean = {k: v for k, v in args.items() if v is not None}
            try:
                ok_, text = srv.call(tool, clean, timeout=60)
            except Exception as e:
                return fail(str(e)[:300])
            return Result(ok_, text or ("Done." if ok_ else "It failed."))
        return Tool(name, "mcp", {"es": f"{title} ({srv.name})", "en": f"{title} ({srv.name})"},
                    f"{desc[:380]} (MCP server «{srv.name}»)", [title, first], run, params=params,
                    risk="safe" if ann.get("readOnlyHint") else "once", reads_only=bool(ann.get("readOnlyHint")),
                    kind="mcp", timeout=70)

    def _idle_loop(self):
        while True:
            time.sleep(30)
            for srv in list(self.servers.values()):
                if (srv.proc or srv.session) and time.time() - srv.used > IDLE:
                    srv.stop()

    def info(self) -> list[dict]:
        out = []
        for s in (self.core.cfg.get("mcp") or {}).get("servers", []):
            name = s.get("name", "")
            srv = self.servers.get(name)
            st = self.state.get(name, {})
            c = self.cache.get(name) or {}
            out.append({**s, "running": bool(srv and (srv.proc and srv.proc.poll() is None or srv.session)),
                        "tools": st.get("tools", len(c.get("tools", [])) if c.get("sig") == signature(s) else None),
                        "listing": bool(st.get("listing")), "error": st.get("error"),
                        "names": [t["name"] for t in c.get("tools", [])][:60]})
        return out

    def _announce(self):
        try:
            self.core.send_threadsafe({"type": "mcp", "servers": self.info()})
        except Exception:
            pass

    def stop_all(self):
        for s in self.servers.values():
            s.stop()


def claude_desktop_servers() -> list[dict]:
    """The servers set up in Claude Desktop (or mcpo's file in the same shape): to import them."""
    out = []
    for p in (Path(os.environ.get("APPDATA", "")) / "Claude" / "claude_desktop_config.json",
              Path.home() / ".config" / "mcpo" / "config.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for name, s in (d.get("mcpServers") or {}).items():
            out.append({"name": name, "command": s.get("command", ""), "args": s.get("args", []), "env": s.get("env", {}),
                        "url": s.get("url", ""), "enabled": True})
    return out
