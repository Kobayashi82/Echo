"""The web server: the same port as the WebSocket serves ui/, so Echo opens in a browser (http://localhost:8770/).

Who may connect:
- From this PC: always, but only through a name that is this PC (localhost or an IP), so a web page can't reach
  Echo by pointing its own domain at 127.0.0.1, and a WebSocket only from Echo's own pages (or a client with no page).
- From another device: only with web.lan on, and with the key (?key=… once; then a cookie remembers it). Without it
  the device gets a page that asks for the key (ui/key.html).
- Through a trusted proxy (web.proxy, e.g. the VPS's Caddy with Authelia in front, over WireGuard): requests from
  web.proxy_from pass without the key, since the proxy already checked who it is.
"""
from __future__ import annotations

import ipaddress
import mimetypes
import secrets
import socket
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, urlencode

from websockets.datastructures import Headers
from websockets.http11 import Response

from .config import ROOT

UI = (ROOT / "ui").resolve()
TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html",
         ".svg": "image/svg+xml", ".json": "application/json", ".png": "image/png", ".woff2": "font/woff2"}
COOKIE = "echo_key"
# what the page that asks for the key may load without it (nothing about her or the user)
KEY_PAGE_FILES = {"/key.html", "/i18n.js", "/icon.svg"}


def new_key() -> str:
    return secrets.token_urlsafe(12)


def lan_address() -> str | None:
    """This PC's address in the local network (the route out; nothing is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


def _is_local(addr: str) -> bool:
    try:
        return ipaddress.ip_address(addr.split("%")[0]).is_loopback
    except ValueError:
        return False


def _host_ok(host: str) -> bool:
    """The Host header names this PC by an address or as localhost (no other domain)."""
    name = urlsplit("//" + host).hostname or ""
    if name == "localhost":
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def _addresses(text: str) -> set[str]:
    return {a.strip() for a in str(text or "").replace(";", ",").split(",") if a.strip()}


def _key_given(request) -> str | None:
    q = parse_qs(urlsplit(request.path).query).get("key")
    if q:
        return q[0]
    c = SimpleCookie()
    try:
        c.load(request.headers.get("Cookie", ""))
    except Exception:
        return None
    return c[COOKIE].value if COOKIE in c else None


def _text(status: int, reason: str, text: str) -> Response:
    body = text.encode()
    return Response(status, reason, Headers([("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(body))),
                                             ("Connection", "close")]), body)


def process_request(core):
    """websockets' hook: a page or file is answered here; a WebSocket upgrade goes on (None) if allowed."""
    def handler(connection, request):
        web = core.cfg.get("web", {})
        addr = connection.remote_address[0] if connection.remote_address else ""
        local = _is_local(addr)
        host = request.headers.get("Host", "")
        given = _key_given(request)
        keyed = bool(web.get("key")) and given is not None and secrets.compare_digest(given, web["key"])
        proxied = bool(web.get("proxy")) and addr in _addresses(web.get("proxy_from", ""))
        if local:
            if not _host_ok(host):
                return _text(403, "Forbidden", "Echo: open it as http://localhost:8770/")
        elif not proxied and not (web.get("lan") and keyed):
            if "websocket" in request.headers.get("Upgrade", "").lower():
                return _text(403, "Forbidden", "Echo: this device needs the key (Ajustes › General › Navegador).")
            # a page that asks for the key (or says other devices are off: the port is open for the proxy);
            # a wrong key comes back to it marked
            url = urlsplit(request.path)
            if url.path in KEY_PAGE_FILES:
                return _file(UI / url.path.lstrip("/"), 200)
            to = "/key.html?off=1" if not web.get("lan") else "/key.html?bad=1" if "key" in parse_qs(url.query) else "/key.html"
            return Response(302, "Found", Headers([("Location", to), ("Content-Length", "0"), ("Connection", "close"),
                                                   ("Cache-Control", "no-store")]), b"")

        upgrade = "websocket" in request.headers.get("Upgrade", "").lower()
        if upgrade:
            origin = request.headers.get("Origin")
            # Echo's own pages: the app (echo://app) or a page served here (same host); or no page at all (a script, the app)
            if origin is None or origin == "echo://app" or origin in (f"http://{host}", f"https://{host}") or keyed:
                return None
            return _text(403, "Forbidden", "Echo: WebSocket from another site")

        url = urlsplit(request.path)
        q = parse_qs(url.query)
        if "key" in q and keyed:
            # remember the key in a cookie and take it out of the address bar
            rest = {k: v for k, v in q.items() if k != "key"}
            loc = url.path + ("?" + urlencode(rest, doseq=True) if rest else "")
            return Response(302, "Found", Headers([("Location", loc), ("Content-Length", "0"), ("Connection", "close"),
                ("Set-Cookie", f"{COOKIE}={given}; Max-Age=31536000; Path=/; SameSite=Strict; HttpOnly")]), b"")
        return _file(UI / (url.path.lstrip("/") or "index.html"), 200)
    return handler


def _file(path: Path, status: int = 200) -> Response:
    """A file of ui/ (nothing outside it)."""
    f = path.resolve()
    if not f.is_relative_to(UI) or not f.is_file():
        return _text(404, "Not Found", "Not found")
    body = f.read_bytes()
    ctype = TYPES.get(f.suffix.lower()) or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
    if ctype.startswith("text/") or ctype.endswith(("javascript", "json")):
        ctype += "; charset=utf-8"
    return Response(status, "OK",
                    Headers([("Content-Type", ctype), ("Content-Length", str(len(body))),
                             ("Cache-Control", "no-cache"), ("Connection", "close")]), body)
