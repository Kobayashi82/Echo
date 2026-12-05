"""Where Echo keeps what it learns and does (data/, not in git): small JSON files written atomically."""
from __future__ import annotations

import json
import os
import threading
import time

from .config import ROOT

DATA_DIR = ROOT / "data"
_lock = threading.Lock()


def read_json(name: str, default):
    try:
        return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(name: str, value) -> None:
    """Write through a temporary file, so a crash never leaves half a file."""
    with _lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        path = DATA_DIR / name
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(value, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)


def append_jsonl(name: str, record: dict) -> None:
    with _lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(DATA_DIR / name, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_jsonl(name: str, last: int = 500) -> list[dict]:
    try:
        lines = (DATA_DIR / name).read_text(encoding="utf-8").splitlines()[-last:]
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def now() -> float:
    return time.time()
