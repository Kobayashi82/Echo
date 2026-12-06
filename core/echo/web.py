"""The web server: the same port as the WebSocket serves ui/, so Echo opens in a browser (http://localhost:8770/).

Who may connect:
- From this PC: always, but only through a name that is this PC (localhost or an IP), so a web page can't reach
  Echo by pointing its own domain at 127.0.0.1, and a WebSocket only from Echo's own pages (or a client with no page).
- From another device of the local network (a private address, by IP): with web.lan on. No key: the network is the
  user's own. With it off, such a device gets a page saying so (ui/lan-off.html).
- Through a trusted proxy (web.proxy, the VPS's Caddy with Authelia in front, over WireGuard): requests from
  web.proxy_from pass, since the proxy already checked who it is. Nothing else from outside.
"""
from __future__ import annotations

import ipaddress
import mimetypes
import socket
from pathlib import Path
from urllib.parse import urlsplit

from websockets.datastructures import Headers
from websockets.http11 import Response

from .config import ROOT

UI = (ROOT / "ui").resolve()
TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html",
         ".svg": "image/svg+xml", ".json": "application/json", ".png": "image/png", ".woff2": "font/woff2"}
# what a device may load while other devices are off (the page that says so; nothing about her or the user)
OFF_PAGE_FILES = {"/lan-off.html", "/i18n.js", "/icon.svg"}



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



def _text(status: int, reason: str, text: str) -> Response:
    body = text.encode()
    return Response(status, reason, Headers([("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(body))),
                                             ("Connection", "close")]), body)


def _in_lan(addr: str) -> bool:
    """A device of the local network (a private or link-local address)."""
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_link_local


def process_request(core):
    """websockets' hook: a page or file is answered here; a WebSocket upgrade goes on (None) if allowed."""
    def handler(connection, request):
        web = core.cfg.get("web", {})
        addr = connection.remote_address[0] if connection.remote_address else ""
        host = request.headers.get("Host", "")
        upgrade = "websocket" in request.headers.get("Upgrade", "").lower()
        proxied = bool(web.get("proxy")) and addr in _addresses(web.get("proxy_from", ""))
        if not proxied:
            if not _is_local(addr) and not _in_lan(addr):
                return _text(403, "Forbidden", "Echo: only from this PC, the local network or the proxy.")
            if not _host_ok(host):
                return _text(403, "Forbidden", "Echo: open it by this PC's address (http://localhost:8770/ here).")
            if not _is_local(addr) and not web.get("lan"):
                # the port is open for the proxy, but other devices are off: a page that says so and where to switch them on
                if upgrade:
                    return _text(403, "Forbidden", "Echo: other devices are off (Ajustes › General › Navegador).")
                path = urlsplit(request.path).path
                if path in OFF_PAGE_FILES:
                    return _file(UI / path.lstrip("/"))
                return Response(302, "Found", Headers([("Location", "/lan-off.html"), ("Content-Length", "0"),
                                                       ("Connection", "close"), ("Cache-Control", "no-store")]), b"")
        if upgrade:
            origin = request.headers.get("Origin")
            # Echo's own pages: the app (echo://app) or a page served here (same host); or no page at all (a script, the app)
            if origin is None or origin == "echo://app" or origin in (f"http://{host}", f"https://{host}"):
                return None
            return _text(403, "Forbidden", "Echo: WebSocket from another site")
        return _file(UI / (urlsplit(request.path).path.lstrip("/") or "index.html"))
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
