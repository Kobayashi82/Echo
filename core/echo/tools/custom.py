"""Her own tools without programming: one JSON file per tool in data/tools/ (the format of K-Desktop's assistant,
so its files work as they are; schema: data/tools/tool.schema.json, written there for editors to check against).

Types:
    http      a request: url, method, headers, query, body (JSON) or bodyText; «pick» takes a part of the JSON answer
    script    a .ps1, .bat, .cmd, .py, .js or .exe with arguments and environment; what it prints is the result
    kdesktop  one of the user's K-Desktop commands, by its name
    routine   steps in order: another tool with arguments, a K-Desktop command, or a wait

Everywhere: {{parameter}} is what the model gave, {{secret:name}} a secret from the vault (vault.py; Ajustes › Secretos),
never written in the file. «say» is what she is told to say when it ends well or badly ({{result}}, {{result.field}},
{{status}} and the parameters too). The files are read again as soon as one changes: no restart.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import Result, Tool, fail
from .. import store, vault

LOG = logging.getLogger("echo")
FOLDER = store.DATA_DIR / "tools"
TYPES = ("http", "script", "kdesktop", "routine")
RISKS = {"safe": "safe", "once": "once", "askOnce": "once", "always": "always", "askAlways": "always"}
NAME_RE = re.compile(r"^(?!mcp_|kd_|kde_)[a-z][a-z0-9_]{1,47}$")
PARAM_TYPES = ("string", "number", "integer", "boolean")


# what `uv run` puts in Echo's environment for its own Python: inherited, it breaks other Pythons (a uvx server, a
# .py script: «SRE module mismatch»)
OWN_PYTHON = ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "UV_INTERNAL__PYTHONHOME", "UV_RUN_RECURSION_DEPTH", "__PYVENV_LAUNCHER__")


def child_env(extra: dict | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in OWN_PYTHON}
    env.update(extra or {})
    return env


class MissingSecret(Exception):
    pass


# ---------- templates ----------
def _value(path: str, data):
    """«result.items.0.name» inside the answer."""
    for part in path.split("."):
        if isinstance(data, dict):
            data = data.get(part)
        elif isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        else:
            return None
    return data


def fill(text: str, args: dict, extra: dict | None = None) -> str:
    """{{name}} -> the argument, {{secret:x}} -> the vault's x, {{result.y}} -> from extra."""
    def one(m):
        key = m.group(1).strip()
        if key.startswith("secret:"):
            v = vault.get(key[7:])
            if v is None:
                raise MissingSecret(key[7:])
            return v
        if extra and (key in extra or key.split(".")[0] in extra):
            v = extra.get(key) if key in extra else _value(key, extra)
        else:
            v = args.get(key)
        if v is None:
            return ""
        return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return re.sub(r"\{\{([^{}]+)\}\}", one, text)


def fill_json(value, args: dict):
    """The body: strings filled in; a string that is only «{{p}}» keeps the argument's own type (a number, true)."""
    if isinstance(value, str):
        m = re.fullmatch(r"\{\{\s*([A-Za-z_]\w*)\s*\}\}", value)
        if m and m.group(1) in args:
            return args[m.group(1)]
        return fill(value, args)
    if isinstance(value, list):
        return [fill_json(v, args) for v in value]
    if isinstance(value, dict):
        return {k: fill_json(v, args) for k, v in value.items()}
    return value


def pick(data, spec: str):
    """«state», «attributes.temperature», «items.0.name»; «{name,state}» keeps only those fields (of each, in a list)."""
    spec = spec.strip()
    if spec.startswith("{") and spec.endswith("}"):
        keys = [k.strip() for k in spec[1:-1].split(",") if k.strip()]
        keep = lambda d: {k: _value(k, d) for k in keys} if isinstance(d, dict) else d
        return [keep(d) for d in data] if isinstance(data, list) else keep(data)
    return _value(spec, data)


def _short(v, limit=1500) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return s if len(s) <= limit else s[:limit] + "…"


# ---------- checking a file ----------
def check(d: dict, file: str) -> list[str]:
    """What is wrong with a tool's file, in words for a person (empty: fine)."""
    e = []
    if not isinstance(d, dict):
        return ["the file must hold one JSON object"]
    if not NAME_RE.match(str(d.get("name", ""))):
        e.append("«name»: lowercase letters, numbers and _, 2 to 48 (mcp_, kd_ and kde_ are taken)")
    t = d.get("type")
    if t not in TYPES:
        e.append(f"«type» must be one of {', '.join(TYPES)}")
    if not str(d.get("description", "")).strip():
        e.append("«description» is missing: what it does and when to use it, for the model")
    ex = d.get("examples", [])
    if not isinstance(ex, list) or not all(isinstance(x, str) and x.strip() for x in ex):
        e.append("«examples» must be a list of sentences")
    elif not ex:
        e.append("«examples» is empty: without sentences that ask for it, it is never offered")
    params = d.get("parameters", {})
    if not isinstance(params, dict):
        e.append("«parameters» must be an object")
    else:
        for k, p in params.items():
            if not re.match(r"^[A-Za-z_]\w{0,39}$", k) or k in ("result", "status"):
                e.append(f"parameter «{k}»: a name of letters, numbers and _ (not result or status)")
            if not isinstance(p, dict) or p.get("type") not in PARAM_TYPES:
                e.append(f"parameter «{k}»: «type» must be {', '.join(PARAM_TYPES)}")
    if d.get("risk") not in (None, *RISKS):
        e.append("«risk»: safe, once or always")
    if t == "http":
        r = d.get("request")
        if not isinstance(r, dict) or not re.match(r"^https?://", str(r.get("url", ""))):
            e.append("«request.url» must start with http:// or https://")
        elif "body" in r and "bodyText" in r:
            e.append("«request»: body or bodyText, not both")
    if t == "script":
        s = d.get("script")
        if not isinstance(s, dict) or not re.search(r"\.(ps1|bat|cmd|py|js|exe)$", str(s.get("file", "")), re.I):
            e.append("«script.file»: a .ps1, .bat, .cmd, .py, .js or .exe")
        elif not _script_path(s["file"]).exists():
            e.append(f"«script.file»: {s['file']} is not there")
    if t == "kdesktop" and not str(d.get("command", "")).strip():
        e.append("«command»: the name of one of your K-Desktop commands")
    if t == "routine":
        steps = d.get("steps")
        if not isinstance(steps, list) or not steps:
            e.append("«steps»: a list of steps")
        else:
            for i, st in enumerate(steps, 1):
                if not isinstance(st, dict) or sum(k in st for k in ("tool", "command", "wait")) != 1:
                    e.append(f"step {i}: one of «tool», «command» or «wait»")
    return e


def _script_path(file: str) -> Path:
    p = Path(os.path.expandvars(file))
    return p if p.is_absolute() else FOLDER / p


# ---------- running ----------
class CustomTools:
    def __init__(self, core):
        self.core = core
        self.tools: list[Tool] = []
        self.files: list[dict] = []          # for Ajustes: each file, its tool or what is wrong with it
        self._sig = None
        self._checked = 0.0

    def refresh(self, force: bool = False) -> bool:
        """Reads the folder again if a file changed (looked at every few seconds). True when the tools changed."""
        now = time.time()
        if not force and now - self._checked < 3:
            return False
        self._checked = now
        try:
            FOLDER.mkdir(parents=True, exist_ok=True)
            _write_schema()
            paths = sorted(p for p in FOLDER.glob("*.json") if p.name != "tool.schema.json")
            sig = [(p.name, p.stat().st_mtime) for p in paths]
        except OSError:
            return False
        if sig == self._sig and not force:
            return False
        self._sig = sig
        tools, files, names = [], [], set()
        for p in paths:
            info = {"file": p.name, "name": "", "title": "", "type": "", "errors": []}
            try:
                d = json.loads(p.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as ex:
                info["errors"] = [f"it isn't valid JSON: {ex}"]
                files.append(info); continue
            info.update(name=d.get("name", ""), title=d.get("title", ""), type=d.get("type", ""),
                        enabled=d.get("enabled", True) is not False)
            errs = check(d, p.name)
            if d.get("name") in names:
                errs.append("another file already has this «name»")
            info["errors"] = errs
            files.append(info)
            if errs or d.get("enabled") is False:
                continue
            names.add(d["name"])
            tools.append(self._tool(d))
        self.tools, self.files = tools, files
        LOG.info("custom tools: %d (%d files, %d with errors)", len(tools), len(files), sum(1 for f in files if f["errors"]))
        try:                                               # Ajustes shows it at once
            self.core.send_threadsafe({"type": "custom_tools", "files": files, "folder": str(FOLDER)})
        except Exception:
            pass
        try:
            self.core.toolbox.chooser.warm(tools)          # their example sentences to vectors
        except Exception:
            pass
        return True

    def _tool(self, d: dict) -> Tool:
        params = {}
        required = d.get("required")
        for k, p in (d.get("parameters") or {}).items():
            spec = {kk: vv for kk, vv in p.items() if kk in ("type", "description", "enum", "default", "minimum", "maximum")}
            if required is not None and k not in required and "default" not in spec:
                spec["default"] = None
            params[k] = spec
        t = d["type"]
        title = d.get("title") or d["name"].replace("_", " ").capitalize()
        return Tool(d["name"], "custom", {"es": title, "en": title}, d["description"].strip(),
                    [x.strip() for x in d.get("examples", [])], lambda args, ctx, d=d: self.run(d, args, ctx),
                    params=params, risk=RISKS.get(d.get("risk") or ("once" if t == "script" else "safe")),
                    reads_only=bool(d.get("readsOnly")), kind="custom",
                    timeout=float(d.get("timeout") or (30 if t == "script" else 15)))

    def run(self, d: dict, args: dict, ctx) -> Result:
        args = {k: v for k, v in args.items()}
        say = d.get("say") or {}
        try:
            ok_, result, status = getattr(self, "_" + d["type"])(d, args, ctx)
        except MissingSecret as ex:
            return fail(f"The secret «{ex}» isn't saved: the user can add it in Ajustes › Herramientas › Secretos.")
        except subprocess.TimeoutExpired:
            ok_, result, status = False, "it took too long", None
        except Exception as ex:
            LOG.exception("custom tool %s", d["name"])
            ok_, result, status = False, str(ex), None
        extra = {"result": result, "status": status}
        try:
            line = fill(say["ok" if ok_ else "error"], args, extra) if say.get("ok" if ok_ else "error") else ""
        except MissingSecret:
            line = ""
        if not ok_:
            return fail(line or f"It failed: {_short(result, 300)}")
        if d.get("readsOnly"):
            return Result(True, (line + " " if line else "") + f"Result: {_short(result)}")
        if line:
            return Result(True, f"Done. Tell the user: {line}")
        return Result(True, f"Done{': ' + _short(result, 600) if result not in (None, '') else '.'}")

    # http: a request; the answer (or the part «pick» takes) is the result
    def _http(self, d, args, ctx):
        import httpx
        r = d["request"]
        url = fill(r["url"], args)
        headers = {k: fill(v, args) for k, v in (r.get("headers") or {}).items()}
        query = {k: fill(v, args) for k, v in (r.get("query") or {}).items()}
        kw = {"headers": headers, "params": query or None}
        if "body" in r:
            kw["json"] = fill_json(r["body"], args)
        elif "bodyText" in r:
            kw["content"] = fill(r["bodyText"], args).encode()
            headers.setdefault("Content-Type", r.get("contentType", "text/plain; charset=utf-8"))
        method = r.get("method") or ("POST" if ("body" in r or "bodyText" in r) else "GET")
        res = httpx.request(method, url, timeout=float(d.get("timeout") or 15), follow_redirects=True, **kw)
        try:
            data = res.json()
        except ValueError:
            data = res.text.strip()
        if r.get("pick") and not isinstance(data, str):
            data = pick(data, r["pick"])
        return res.status_code < 400, data, res.status_code

    # script: what it prints is the result; ended with an error code, it failed
    def _script(self, d, args, ctx):
        s = d["script"]
        path = _script_path(s["file"])
        ext = path.suffix.lower()
        extra = [fill(a, args) for a in s.get("args", [])]
        if ext == ".ps1":
            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path)]
        elif ext in (".bat", ".cmd"):
            cmd = ["cmd", "/c", str(path)]
        elif ext == ".py":
            cmd = ["uv", "run", "--quiet", str(path)] if shutil.which("uv") else ["python", str(path)]
        elif ext == ".js":
            cmd = ["node", str(path)]
        else:
            cmd = [str(path)]
        env = child_env({**{k: fill(v, args) for k, v in (s.get("env") or {}).items()}, "PYTHONIOENCODING": "utf-8"})
        p = subprocess.run(cmd + extra, capture_output=True, timeout=float(d.get("timeout") or 30), cwd=str(path.parent),
                           env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (p.stdout or b"").decode("utf-8", "replace").strip()
        err = (p.stderr or b"").decode("utf-8", "replace").strip()
        return p.returncode == 0, out if p.returncode == 0 else (err or out or f"exit code {p.returncode}"), p.returncode

    # kdesktop: one of the user's K-Desktop commands, by name
    def _kdesktop(self, d, args, ctx):
        return self._command(fill(d["command"], args), ctx)

    def _command(self, name: str, ctx):
        kd = getattr(self.core, "kdesktop", None)
        tool = next((t for t in (kd.tools if kd else []) if t.title.get("es", "").lower() == name.lower()), None)
        if tool is None:
            return False, f"K-Desktop has no command called «{name}»", None
        r = tool.run({}, ctx)
        return r.ok, r.text, None

    # routine: steps in order (a tool, a command, a wait); a failed step stops it unless continueOnError
    def _routine(self, d, args, ctx):
        done = []
        for i, st in enumerate(d["steps"], 1):
            if "wait" in st:
                time.sleep(min(30, float(st["wait"])))
                continue
            if "command" in st:
                ok_, text, _ = self._command(fill(st["command"], args), ctx)
            else:
                tool = self.core.toolbox.get(st["tool"])
                if tool is None or tool.name == d["name"]:
                    ok_, text = False, f"there is no tool «{st['tool']}» on"
                else:
                    a, problem = self.core.toolbox.check_args(tool, fill_json(st.get("arguments") or {}, args))
                    r = tool.run(a, ctx) if not problem else Result(False, problem)
                    ok_, text = r.ok, r.text
            done.append(f"{i}: {text}")
            if not ok_ and not st.get("continueOnError"):
                return False, f"step {i} failed ({text})", None
        return True, " ".join(done), None


def _write_schema():
    """The schema next to the files, for editors (VS Code checks a file that names it in «$schema»)."""
    target = FOLDER / "tool.schema.json"
    src = Path(__file__).with_name("tool.schema.json")
    try:
        if not target.exists() or target.stat().st_mtime < src.stat().st_mtime:
            target.write_bytes(src.read_bytes())
    except OSError:
        pass


EXAMPLE = {
    "$schema": "tool.schema.json",
    "name": "mi_herramienta",
    "title": "Mi herramienta",
    "type": "http",
    "description": "What it does and when to use it, in one or two sentences, for the model.",
    "examples": ["una frase que la pida", "otra forma de pedirla"],
    "parameters": {"ciudad": {"type": "string", "description": "the city"}},
    "request": {"url": "https://wttr.in/{{ciudad}}?format=3"},
    "readsOnly": True,
    "say": {"error": "No he podido mirarlo."},
}
