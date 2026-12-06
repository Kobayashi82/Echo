"""Secrets (tokens, passwords, API keys): in config/secrets.json, each one encrypted with Windows' DPAPI, so only this
Windows user on this PC can read them. They never go in config.json, in what is sent to the pages, or to the model."""
from __future__ import annotations

import base64
import ctypes
import json
import threading
from ctypes import wintypes

from .config import CONFIG_DIR

FILE = CONFIG_DIR / "secrets.json"
_LOCK = threading.Lock()


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


_crypt32 = ctypes.windll.crypt32
_kernel32 = ctypes.windll.kernel32
ENTROPY = b"Echo secrets"


def _call(fn, data: bytes) -> bytes:
    src = ctypes.create_string_buffer(data, len(data))
    ent = ctypes.create_string_buffer(ENTROPY, len(ENTROPY))
    blob_in, blob_ent, blob_out = _Blob(len(data), src), _Blob(len(ENTROPY), ent), _Blob()
    if not fn(ctypes.byref(blob_in), None, ctypes.byref(blob_ent), None, None, 0x1, ctypes.byref(blob_out)):   # UI_FORBIDDEN
        raise OSError(ctypes.FormatError())
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        _kernel32.LocalFree(blob_out.pbData)


def _protect(data: bytes) -> bytes:
    return _call(_crypt32.CryptProtectData, data)


def _unprotect(data: bytes) -> bytes:
    return _call(_crypt32.CryptUnprotectData, data)


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(items: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2), encoding="utf-8")
    tmp.replace(FILE)


def get(name: str) -> str | None:
    raw = _load().get(name)
    if not raw:
        return None
    try:
        return _unprotect(base64.b64decode(raw)).decode("utf-8")
    except (OSError, ValueError):
        return None             # another user or another PC: as if it weren't there


def put(name: str, value: str) -> None:
    with _LOCK:
        items = _load()
        items[name] = base64.b64encode(_protect(value.encode("utf-8"))).decode("ascii")
        _save(items)


def remove(name: str) -> None:
    with _LOCK:
        items = _load()
        if items.pop(name, None) is not None:
            _save(items)


def names() -> list[str]:
    """The names of the saved secrets (never their values): for Ajustes › Secretos."""
    return sorted(_load())


def has(name: str) -> bool:
    return get(name) is not None
