"""What she knows («Lo que sabe»): the user's folders, read and indexed by meaning, so she can search them and say where
she found something.

- Folders in cfg["knowledge"]["folders"]. Documents only (text, Word, PDF also scanned, Excel, PowerPoint, OpenDocument,
  RTF, HTML: doctext.py); programs' folders and caches are skipped (tools/files.JUNK).
- Each document is cut in pieces of about 900 characters (by paragraphs, a little overlap) and each piece gets its
  EmbeddingGemma vector. Kept in data/knowledge/ (vectors as float16 + the pieces' text), apart from meaning.py's
  cache. A file is read again only when it changes; a removed one leaves the index.
- The indexer is one background thread. It waits while she is busy (listening, thinking, talking) so turns are never
  slowed down, and looks for changes every 20 minutes or when the folders change.
- search(): meaning (the query against every piece) plus the query's words, the best pieces grouped by file.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from pathlib import Path

import numpy as np

from .store import DATA_DIR

LOG = logging.getLogger("echo")
DIR = DATA_DIR / "knowledge"
PIECE, OVERLAP = 900, 150
RESCAN = 20 * 60
BATCH = 8                                  # pieces per call to the model: short, so a turn never waits long for it


def _exts() -> set[str]:
    from .doctext import HTML, OFFICE, TEXT
    return (TEXT | HTML | OFFICE | {".pdf", ".rtf"}) - {".json", ".xml", ".log", ".ini", ".cfg", ".conf", ".toml", ".yaml", ".yml"}


def pieces(text: str) -> list[tuple[int, str]]:
    """(start, text) pieces of about PIECE characters, cut at paragraph or sentence ends where it can."""
    text = re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    out, i, n = [], 0, len(text)
    while i < n:
        end = min(n, i + PIECE)
        if end < n:
            window = text[i + PIECE // 2:end]
            cut = max(window.rfind("\n\n"), window.rfind(". "), window.rfind("\n"))
            if cut > 0:
                end = i + PIECE // 2 + cut + 1
        chunk = text[i:end].strip()
        if len(chunk) > 40:
            out.append((i, chunk))
        if end >= n:
            break
        nxt = max(i + 1, end - OVERLAP)
        line, space = text.find("\n", nxt, end), text.find(" ", nxt, end)      # start at a line or a word, not mid-word
        i = line + 1 if line != -1 else space + 1 if space != -1 else nxt
    return out


class Knowledge:
    def __init__(self, core):
        self.core = core
        self.files: dict[str, dict] = {}          # path -> {mtime, size, n, error?}
        self.meta: list[dict] = []                # per piece: {p: path, s: start, t: text}
        self.vecs = np.zeros((0, 768), np.float16)
        self.lock = threading.RLock()
        self.state = {"running": False, "done": 0, "total": 0, "current": "", "last": 0.0}
        self.wake = threading.Event()
        self._stop = False
        self._load()
        self.thread = threading.Thread(target=self._loop, name="knowledge", daemon=True)
        self.thread.start()

    # ---------- config ----------
    @property
    def folders(self) -> list[str]:
        return [f for f in self.core.cfg.get("knowledge", {}).get("folders", []) if f]

    def enabled(self) -> bool:
        return bool(self.folders)

    def rescan(self):
        self.wake.set()

    def stop(self):
        self._stop = True
        self.wake.set()

    # ---------- storage ----------
    def _load(self):
        try:
            data = json.loads((DIR / "index.json").read_text(encoding="utf-8"))
            vecs = np.load(DIR / "vectors.npy")
            if len(vecs) == len(data["meta"]):
                self.files, self.meta, self.vecs = data["files"], data["meta"], vecs
        except (OSError, ValueError, KeyError):
            pass

    def _save(self):
        DIR.mkdir(parents=True, exist_ok=True)
        with self.lock:
            meta, files, vecs = list(self.meta), dict(self.files), self.vecs.copy()
        tmp = DIR / "vectors.tmp.npy"
        np.save(tmp, vecs)
        tmp.replace(DIR / "vectors.npy")
        t2 = DIR / "index.tmp.json"
        t2.write_text(json.dumps({"files": files, "meta": meta}, ensure_ascii=False), encoding="utf-8")
        t2.replace(DIR / "index.json")

    # ---------- what the screens show ----------
    def info(self) -> dict:
        with self.lock:
            ok = [p for p, f in self.files.items() if f.get("n")]
            bad = [{"path": p, "error": f["error"]} for p, f in self.files.items() if f.get("error")]
        return {"type": "knowledge_state", "folders": self.folders, "files": len(ok), "pieces": len(self.meta),
                "missing": [f for f in self.folders if not os.path.isdir(f)],
                "failed": bad[:30], "failed_count": len(bad), **self.state}

    def _report(self):
        try:
            self.core.send_threadsafe(self.info())
        except Exception:
            pass

    # ---------- indexing ----------
    def _busy(self) -> bool:
        return getattr(self.core, "state", "idle") in ("listening", "thinking", "speaking", "loading")

    def _wanted(self) -> dict[str, tuple[float, int]]:
        from .tools.files import JUNK
        exts, out = _exts(), {}
        for root in self.folders:
            if not os.path.isdir(root):
                continue
            for dirpath, dirs, names in os.walk(root):
                dirs[:] = [d for d in dirs if not JUNK.search("\\" + d + "\\")]
                for n in names:
                    if os.path.splitext(n)[1].lower() in exts:
                        p = os.path.join(dirpath, n)
                        try:
                            st = os.stat(p)
                        except OSError:
                            continue
                        if 0 < st.st_size <= 30 * 2**20:
                            out[p] = (st.st_mtime, st.st_size)
        return out

    def _drop(self, paths: set[str]):
        with self.lock:
            keep = [i for i, m in enumerate(self.meta) if m["p"] not in paths]
            if len(keep) != len(self.meta):
                self.meta = [self.meta[i] for i in keep]
                self.vecs = self.vecs[keep] if keep else np.zeros((0, 768), np.float16)
            for p in paths:
                self.files.pop(p, None)

    def _embed(self, texts: list[str]) -> np.ndarray:
        """Vectors for the pieces, a few at a time, waiting while she is busy (the model is shared with her turns)."""
        m = self.core.brain.meaning
        from .meaning import PROMPTS
        out = []
        for i in range(0, len(texts), BATCH):
            while self._busy() and not self._stop:
                time.sleep(0.5)
            with m._lock:
                m._open()
                out.append(m._run([PROMPTS["document"] + t for t in texts[i:i + BATCH]]))
        return np.concatenate(out) if out else np.zeros((0, 768), np.float32)

    def _index_once(self):
        from .doctext import Unreadable, extract
        wanted = self._wanted()
        with self.lock:
            gone = {p for p in self.files if p not in wanted}
        if gone:
            self._drop(gone)
        todo = [p for p, (mt, sz) in wanted.items()
                if not (p in self.files and self.files[p]["mtime"] == mt and self.files[p]["size"] == sz)]
        self.state.update(running=bool(todo), done=0, total=len(todo), current="")
        self._report()
        last_save = time.time()
        for k, p in enumerate(sorted(todo, key=lambda x: -wanted[x][0])):          # newest first
            if self._stop or set(self.folders) != set(self._folders_at_start):
                break
            self.state.update(done=k, current=Path(p).name)
            if k % 5 == 0:
                self._report()
            mt, sz = wanted[p]
            try:
                text = extract(p)
                parts = pieces(text)
                vecs = self._embed([t for _, t in parts]).astype(np.float16) if parts else np.zeros((0, 768), np.float16)
                entry = {"mtime": mt, "size": sz, "n": len(parts)}
                if not parts:
                    entry["error"] = "no text"
            except Unreadable as e:
                parts, vecs, entry = [], None, {"mtime": mt, "size": sz, "n": 0, "error": str(e)}
            except Exception as e:
                LOG.info("knowledge: %s: %s", p, e)
                parts, vecs, entry = [], None, {"mtime": mt, "size": sz, "n": 0, "error": str(e)[:120]}
            self._drop({p})
            with self.lock:
                if parts:
                    self.meta += [{"p": p, "s": s, "t": t} for s, t in parts]
                    self.vecs = np.concatenate([self.vecs, vecs]) if len(self.vecs) else vecs
                self.files[p] = entry
            if time.time() - last_save > 30:
                self._save()
                last_save = time.time()
        self._save()
        self.state.update(running=False, done=len(todo), current="", last=time.time())
        self._report()
        if todo:
            LOG.info("knowledge: %d files read; %d files, %d pieces in the index", len(todo), len(self.files), len(self.meta))

    def _loop(self):
        time.sleep(20)                                   # let the core start first
        while not self._stop:
            if self.folders or self.files:
                try:
                    self._folders_at_start = list(self.folders)
                    self._index_once()
                except Exception:
                    LOG.exception("knowledge: indexing failed")
                    self.state["running"] = False
            self.wake.wait(RESCAN)
            self.wake.clear()

    # ---------- search ----------
    def search(self, query: str, limit: int = 5) -> list[dict]:
        """The best pieces for the query: [{path, text, score}], at most two per file."""
        from .memory import keywords, plain
        with self.lock:
            if not self.meta:
                return []
            vecs, meta = self.vecs, list(self.meta)
        q = self.core.brain.meaning.embed([query], "query")[0].astype(np.float32)
        sims = vecs.astype(np.float32) @ q
        words = keywords(query)
        if words:
            bonus = np.array([sum(1 for w in words if w in plain(m["t"])) / len(words) for m in meta], np.float32)
            sims = sims + 0.08 * bonus
        order = np.argsort(-sims)
        out, per = [], {}
        for i in order[:200]:
            m = meta[i]
            if per.get(m["p"], 0) >= 2:
                continue
            if sims[i] < 0.3 and out:
                break
            per[m["p"]] = per.get(m["p"], 0) + 1
            out.append({"path": m["p"], "text": m["t"], "score": float(sims[i])})
            if len(out) >= limit:
                break
        return out
