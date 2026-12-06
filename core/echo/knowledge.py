"""What she knows («Lo que sabe»): the user's folders of documents (and single files), read once, kept up to date and
searched by words and by meaning, so she answers from them and says which document (and page) it comes from.

The design is K-Desktop's assistant's (stage 19, git show fedf695d^:src/KDesktop.Assistant.Tools/Knowledge/), measured
there on this user's documents:
- What is read (KnowledgeFolders, KnowledgeReader): documents (text, Markdown, Word, PowerPoint, PDF, web pages…),
  code and data of a reasonable size, and with the OCR, pictures and the scanned pages of a PDF. Never a whole disk,
  Windows, the programs or the whole user folder; never programs' folders, libraries, builds, a saved page's _files,
  minified code or lock files.
- How (LongText): pieces of some 1200 letters cut at a paragraph, a sentence or a word, never across pages, each with
  its page. Each piece gets EmbeddingGemma's vector (its first 256 numbers: Matryoshka), as half floats.
- On disk (KnowledgeStore): one file per document in data/knowledge/docs/, named by a hash of its path, written whole
  through a temporary file. A changed document is read again (by size and date, or another way of cutting).
- The search (KnowledgeIndex): BM25 by words (rare words count more, light plurals off, the file's name in every
  piece: names, figures and codes are found so) and the cosine of the vectors (a question in other words or another
  language), mixed; the pieces of a document not yet with vectors are found by their words alone.
- The pace (KnowledgeBase, KnowledgePace): one file at a time in the background, resting as long as it works (twice
  as long «gentle», not at all «fast»), and waiting while she is busy (and a moment after), while a game fills the
  screen with the graphics card busy, or when the user paused it.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import os
import re
import threading
import time
from pathlib import Path

import numpy as np

from .store import DATA_DIR

LOG = logging.getLogger("echo")
DIR = DATA_DIR / "knowledge"
DOCS = DIR / "docs"
CHUNKER = "1200-v1"
CHUNK_CHARS = 1200
DIMS = 256
MODEL = "embeddinggemma-300m-q/256"
EMBED_BATCH = 4                     # pieces per run of the model: her turns wait for it, so few at a time
MOST_FILES = 50_000
IDLE_LOOK = 10 * 60                 # how often the folders are looked at again
REST = {"gentle": 2.0, "normal": 1.0, "fast": 0.0}

# ---------------------------------------------------------------- what may be read (KnowledgeFolders, KnowledgeReader)
DOCUMENTS = {".txt", ".text", ".md", ".markdown", ".mdx", ".rst", ".org", ".adoc", ".tex", ".srt", ".vtt", ".eml",
             ".pdf", ".docx", ".docm", ".dotx", ".pptx", ".pptm", ".html", ".htm", ".xhtml", ".odt", ".ods", ".rtf", ".xlsx"}
CODE = {".cs", ".vb", ".fs", ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".java", ".kt", ".c", ".h", ".cpp", ".hpp", ".cc",
        ".go", ".rs", ".rb", ".php", ".swift", ".sql", ".sh", ".ps1", ".psm1", ".bat", ".cmd", ".lua", ".r", ".scala", ".dart",
        ".css", ".scss", ".xaml", ".xml", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".csv", ".tsv", ".gd"}
PICTURES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp", ".gif"}
MAX_DOC_BYTES = 64 << 20
MAX_CODE_BYTES = 2 << 20
MAX_PICTURE_BYTES = 30 << 20
LIBRARY_FOLDERS = {"third_party", "thirdparty", "3rdparty", "third-party", "vendor", "vendors", "deps", "_deps", "external",
                   "extern", "dist", "build", "target"}
LOCK_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "composer.lock", "cargo.lock", "poetry.lock", "pipfile.lock",
              "gemfile.lock", "packages.lock.json", "uv.lock"}
MINIFIED_LINE = 500


def readable(path: str, ocr: bool) -> bool:
    ext = os.path.splitext(path)[1].lower()
    return ext in DOCUMENTS or ext in CODE or (ocr and ext in PICTURES)


def _full(path: str) -> str:
    return os.path.normpath(os.path.abspath(path.strip().strip('"'))).rstrip("\\") or path


def contains(folder: str, path: str) -> bool:
    f, p = folder.lower().rstrip("\\"), path.lower()
    return p == f or p.startswith(f + "\\")


def _system(full: str) -> bool:
    home = os.path.expanduser("~")
    windir = os.environ.get("WINDIR", r"C:\Windows")
    if full.lower() in (home.lower(), windir.lower()):
        return True
    inside = [windir, os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramData", ""),
              os.environ.get("APPDATA", ""), os.environ.get("LOCALAPPDATA", "")]
    return any(i and contains(i, full) for i in inside)


def problem(path: str, chosen: list[str], ocr: bool = True) -> str | None:
    """Why a folder or file can't be one: missing, root (a whole disk), system (Windows, the programs, the whole user
    folder or its AppData), kind (a file that can't be read), already (it or a folder above it is there); None if it can."""
    try:
        full = _full(path)
    except Exception:
        return "missing"
    isfile = os.path.isfile(full)
    if not isfile and not os.path.isdir(full):
        return "missing"
    if not isfile and os.path.splitdrive(full)[1] in ("", "\\"):
        return "root"
    if _system(full):
        return "system"
    if isfile and not readable(full, ocr):
        return "kind"
    if any(contains(_full(c), full) for c in chosen):
        return "already"
    return None


def clean(chosen: list[str]) -> list[str]:
    """The chosen ones that count: full paths, no repeats, none inside another."""
    allp = []
    for c in chosen:
        try:
            f = _full(c)
        except Exception:
            continue
        if f.lower() not in (x.lower() for x in allp):
            allp.append(f)
    return [f for f in allp if not any(o.lower() != f.lower() and contains(o, f) for o in allp)]


def takes(path: str, size: int, ocr: bool, chose: bool = False) -> bool:
    """Whether a file is something to learn from (by its kind and size). One chosen by itself is read whatever its size."""
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    if not chose and (name.startswith("~") or name.startswith(".")):
        return False
    if ext in DOCUMENTS:
        return size <= MAX_DOC_BYTES
    if ext in CODE:
        return size <= MAX_DOC_BYTES if chose else size <= MAX_CODE_BYTES and ".min." not in name.lower() and name.lower() not in LOCK_FILES
    return ocr and ext in PICTURES and size <= MAX_PICTURE_BYTES and (chose or size > 8 * 1024)


def skips_folder(path: str, name: str) -> bool:
    """A folder never walked into: programs', libraries', builds', a saved web page's pictures, hidden ones."""
    from .tools.files import SKIPPED
    n = name.lower()
    if n in SKIPPED or n in LIBRARY_FOLDERS or name.startswith("."):
        return True
    if n.endswith("_files"):
        base = os.path.join(os.path.dirname(path), name[:-6])
        return os.path.exists(base + ".html") or os.path.exists(base + ".htm")
    return False


def minified(text: str) -> bool:
    if len(text) < 4 * MINIFIED_LINE:
        return False
    return len(text) / (1 + text.count("\n")) > MINIFIED_LINE


# ---------------------------------------------------------------- pieces (LongText.Chunks)
def chunks(pages: list[str]) -> list[tuple[int, str]]:
    """(page, text) pieces of some CHUNK_CHARS letters, cut in the last third at the end of a paragraph, else of a sentence,
    else of a word; a piece never runs into the next page (each one says its page)."""
    out = []
    for page, text in enumerate(pages):
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        start, n = 0, len(text)
        while start < n:
            while start < n and text[start].isspace():
                start += 1
            if start >= n:
                break
            end = min(n, start + CHUNK_CHARS)
            if end < n:
                frm = start + CHUNK_CHARS * 2 // 3
                cut = text.rfind("\n\n", frm, end)
                if cut < 0:
                    m = None
                    for m in re.finditer(r"[.!?\n](?=\s)", text[frm:end]):
                        pass
                    cut = frm + m.start() if m else -1
                if cut < 0:
                    cut = text.rfind(" ", frm, end)
                if cut > start:
                    end = cut + 1
            piece = text[start:end].strip()
            if piece:
                out.append((page + 1, piece))
            start = end
    return out


# ---------------------------------------------------------------- words (KnowledgeIndex)
K1, B = 1.2, 0.75
CANDIDATES = 80
COSINE_LOW, COSINE_HIGH = 0.30, 0.62
WORD_WEIGHT = 0.45
MIXED_FLOOR, WORDS_FLOOR = 0.30, 0.34


def stem(w: str) -> str:
    """Light plurals off, in documents and questions: a final «s», then a final «e» after l, n, r, d, j or x
    («papeles» and «papel» → papel, «canciones» → cancion, "invoices" → invoice). Figures as they are."""
    if any(c.isdigit() for c in w):
        return w
    if len(w) >= 4 and w[-1] == "s" and w[-2] != "s":
        w = w[:-1]
    if len(w) >= 5 and w[-1] == "e" and w[-2] in "lnrdjx":
        w = w[:-1]
    return w


def words(text: str) -> list[str]:
    from .memory import plain
    return [stem(w) for w in re.findall(r"\w+", plain(text)) if len(w) > 2 or any(c.isdigit() for c in w)]


def name_words(path: str) -> list[str]:
    """The words of a file's name («FacturaLuz-2026.pdf» → factura, luz, 2026)."""
    stemname = os.path.splitext(os.path.basename(path))[0]
    stemname = re.sub(r"(?<=[a-záéíóúñ])(?=[A-ZÁÉÍÓÚÑ])|[_\-.]+", " ", stemname)
    return words(stemname)


class Doc:
    """A document as the search sees it: its pieces' words and vectors (the texts stay on disk)."""
    __slots__ = ("path", "size", "written", "chunker", "model", "state", "pages", "ocr", "terms", "lengths", "vecs", "error")

    def __init__(self, rec: dict):
        self.path, self.size, self.written = rec["path"], rec["size"], rec["written"]
        self.chunker, self.model, self.state = rec.get("chunker", ""), rec.get("model", ""), rec.get("state", "ready")
        self.pages, self.ocr, self.error = rec.get("pages", 1), rec.get("ocr", False), rec.get("error", "")
        title = name_words(self.path)
        self.terms, self.lengths, vecs = [], [], []
        for p in rec.get("pieces", []):
            ws = words(p["text"])
            counts: dict[str, int] = {}
            for w in ws:
                counts[w] = counts.get(w, 0) + 1
            for w in title:
                counts.setdefault(w, 1)
            self.terms.append(counts)
            self.lengths.append(max(1, len(ws)))
            vecs.append(_unpack(p["vec"]) if p.get("vec") else None)
        self.vecs = vecs


def _pack(v: np.ndarray) -> str:
    return base64.b64encode(v.astype(np.float16).tobytes()).decode()


def _unpack(s: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(s), np.float16).astype(np.float32)


def _doc_file(path: str) -> Path:
    return DOCS / (hashlib.sha1(path.lower().encode("utf-8")).hexdigest()[:24] + ".json")


# ---------------------------------------------------------------- the base
class Knowledge:
    def __init__(self, core):
        self.core = core
        self.docs: dict[str, Doc] = {}            # path (lower) -> Doc
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self._stop = False
        self._force = False                       # «read everything again»
        self.files: dict[str, tuple[int, int]] = {}     # what the folders have now: path -> (size, written)
        self.state = {"phase": "loading", "wait": None, "done": 0, "total": 0, "current": "", "current_pieces": [0, 0],
                      "started": 0.0, "last": 0.0}
        self._busy_until = 0.0
        self._last_report = 0.0
        self.thread = threading.Thread(target=self._loop, name="knowledge", daemon=True)
        self.thread.start()

    # ---------- config ----------
    @property
    def kcfg(self) -> dict:
        return self.core.cfg.get("knowledge", {})

    @property
    def folders(self) -> list[str]:
        return clean([f for f in self.kcfg.get("folders", []) if f])

    def enabled(self) -> bool:
        return bool(self.folders)

    @property
    def excluded(self) -> set[str]:
        return {p.lower() for p in self.kcfg.get("excluded", [])}

    def rescan(self, force: bool = False):
        self._force = self._force or force
        self.wake.set()

    def stop(self):
        self._stop = True
        self.wake.set()

    def forget(self):
        """Forgets everything read (the folders stay: with some, it starts reading them again)."""
        with self.lock:
            self.docs.clear()
        for f in DOCS.glob("*.json"):
            f.unlink(missing_ok=True)
        self.rescan()

    # ---------- disk ----------
    def _load(self):
        DOCS.mkdir(parents=True, exist_ok=True)
        n = 0
        for f in DOCS.glob("*.json"):
            try:
                rec = json.loads(f.read_text(encoding="utf-8"))
                with self.lock:
                    self.docs[rec["path"].lower()] = Doc(rec)
                n += 1
            except Exception:
                f.unlink(missing_ok=True)                  # broken: it is read again
        LOG.info("knowledge: %d documents loaded", n)

    def _write(self, rec: dict):
        DOCS.mkdir(parents=True, exist_ok=True)
        f = _doc_file(rec["path"])
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)

    def _text_of(self, path: str) -> list[dict]:
        try:
            return json.loads(_doc_file(path).read_text(encoding="utf-8")).get("pieces", [])
        except Exception:
            return []

    # ---------- the folders ----------
    def _scan(self) -> dict[str, tuple[int, int]]:
        ocr = self.kcfg.get("ocr", True)
        found: dict[str, tuple[int, int]] = {}
        for root in self.folders:
            if os.path.isfile(root):
                try:
                    st = os.stat(root)
                    if takes(root, st.st_size, ocr, chose=True):
                        found[root] = (st.st_size, int(st.st_mtime))
                except OSError:
                    pass
                continue
            stack = [root]
            while stack and len(found) < MOST_FILES:
                folder = stack.pop()
                try:
                    entries = list(os.scandir(folder))
                except OSError:
                    continue
                for e in entries:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if not skips_folder(e.path, e.name):
                                stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            st = e.stat()
                            if takes(e.path, st.st_size, ocr):
                                found[e.path] = (st.st_size, int(st.st_mtime))
                    except OSError:
                        continue
        return found

    def _wait_reason(self) -> str | None:
        if self.kcfg.get("paused"):
            return "user"
        if getattr(self.core, "state", "idle") in ("listening", "thinking", "speaking", "loading"):
            self._busy_until = time.time() + 5             # a moment after too: the user may go on talking
            return "busy"
        if time.time() < self._busy_until:
            return "busy"
        if _game_on_screen():
            return "game"
        return None

    def _pause_point(self) -> bool:
        """Waits while it should; False when it has to stop."""
        while not self._stop:
            why = self._wait_reason()
            if not why:
                if self.state["wait"]:
                    self.state["wait"] = None
                    self._report(True)
                return True
            if self.state["wait"] != why:
                self.state["wait"] = why
                self._report(True)
            time.sleep(1.0)
        return False

    def _loop(self):
        time.sleep(15)                                     # let the core start first
        self._load()
        self.state["phase"] = "ready"
        while not self._stop:
            try:
                self._round()
            except Exception:
                LOG.exception("knowledge: a round failed")
            self.state.update(phase="ready", current="", current_pieces=[0, 0], last=time.time())
            self._report(True)
            self.wake.wait(IDLE_LOOK)
            self.wake.clear()

    def _round(self):
        if not self.folders:
            with self.lock:
                gone = list(self.docs)
            for k in gone:
                self._drop(k)
            self.files = {}
            return
        self.state["phase"] = "scanning"
        self._report(True)
        self.files = self._scan()
        force, self._force = self._force, False
        here = {p.lower() for p in self.files}
        with self.lock:
            gone = [k for k in self.docs if k not in here]
        for k in gone:
            self._drop(k)
        excluded = self.excluded
        todo = []
        for p, (size, written) in self.files.items():
            if p.lower() in excluded:
                continue
            d = self.docs.get(p.lower())
            if force or d is None or d.size != size or d.written != written or d.chunker != CHUNKER or (d.state == "ready" and d.model != MODEL):
                todo.append(p)
        todo.sort(key=lambda p: -self.files[p][1])          # the newest first
        self.state.update(phase="indexing" if todo else "ready", done=0, total=len(todo), started=time.time())
        self._report(True)
        for k, p in enumerate(todo):
            if self._stop or not self._pause_point():
                return
            if self.wake.is_set():                          # the folders changed: start the round again
                return
            self.state.update(done=k, current=p, current_pieces=[0, 0])
            self._report()
            t0 = time.time()
            self._read(p)
            rest = REST.get(self.kcfg.get("speed", "normal"), 1.0)
            if rest:
                time.sleep(min(30, (time.time() - t0) * rest))
        self.state.update(done=len(todo))
        if todo:
            LOG.info("knowledge: %d files read; %d documents in all", len(todo), len(self.docs))

    def _drop(self, key: str):
        with self.lock:
            d = self.docs.pop(key, None)
        if d:
            _doc_file(d.path).unlink(missing_ok=True)

    def _read(self, path: str):
        from .doctext import Unreadable, pages
        size, written = self.files[path]
        ocr = self.kcfg.get("ocr", True)
        rec = {"path": path, "size": size, "written": written, "chunker": CHUNKER, "model": "", "state": "ready", "pages": 1,
               "ocr": False, "pieces": []}
        try:
            texts, used = pages(path, ocr)
            if os.path.splitext(path)[1].lower() in CODE and minified("\n".join(texts)):
                texts = []
            parts = chunks(texts)
            rec.update(pages=max(1, len(texts)), ocr=used)
            if not parts:
                rec["state"] = "empty"
            else:
                vecs = self._embed([t for _, t in parts], path)
                rec["model"] = MODEL if vecs is not None else ""
                rec["pieces"] = [{"page": pg, "text": t, **({"vec": _pack(vecs[i])} if vecs is not None else {})}
                                 for i, (pg, t) in enumerate(parts)]
        except Unreadable as e:
            rec.update(state="failed", error=str(e))
        except Exception as e:
            LOG.info("knowledge: %s: %s", path, e)
            rec.update(state="failed", error=str(e)[:160])
        self._write(rec)
        with self.lock:
            self.docs[path.lower()] = Doc(rec)

    # ---------- meaning ----------
    def _embed(self, texts: list[str], path: str | None = None, query: bool = False) -> np.ndarray | None:
        """EmbeddingGemma's vectors (first 256 numbers, unit length): a question up to 128 tokens, a piece up to 512. A few
        pieces at a time, waiting while she is busy (the model is shared with her turns)."""
        m = self.core.brain.meaning
        from .meaning import PROMPTS
        prompt, most = (PROMPTS["query"], 128) if query else (PROMPTS["document"], 512)
        out = []
        try:
            for i in range(0, len(texts), 1 if query else EMBED_BATCH):
                if not query and not self._pause_point():
                    return None
                with m._lock:
                    m._open()
                    m._tok.enable_truncation(most)
                    try:
                        v = m._run([prompt + t for t in texts[i:i + (1 if query else EMBED_BATCH)]])
                    finally:
                        m._tok.enable_truncation(256)
                v = v[:, :DIMS]
                out.append(v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9))
                if path:
                    self.state["current_pieces"] = [min(len(texts), i + EMBED_BATCH), len(texts)]
                    self._report()
        except Exception as e:
            LOG.info("knowledge: no vectors (%s): found by words only", e)
            return None
        return np.concatenate(out) if out else np.zeros((0, DIMS), np.float32)

    # ---------- search (KnowledgeIndex.Search) ----------
    def search(self, question: str, most: int = 6, in_file: str = "", per_document: int = 3) -> tuple[list[dict], bool]:
        """The pieces that answer, best first: [{path, page, pages, score, words, meaning, text}], and whether the meaning
        took part."""
        with self.lock:
            docs = [d for d in self.docs.values() if d.state == "ready" and d.terms]
        if in_file:
            wanted = set(name_words(in_file + ".x"))
            named = [d for d in docs if wanted & set(name_words(d.path))]
            if named:
                docs = named
        pieces = [(d, i) for d in docs for i in range(len(d.terms))]
        if not pieces:
            return [], False
        terms = list(dict.fromkeys(words(question)))
        total = len(pieces)
        freq = {t: 0 for t in terms}
        for d, i in pieces:
            c = d.terms[i]
            for t in terms:
                if t in c:
                    freq[t] += 1
        known = [t for t in terms if freq[t] > 0]
        idf = {t: math.log(1 + (total - freq[t] + 0.5) / (freq[t] + 0.5)) for t in known}
        weight = sum(idf.values()) + (len(terms) - len(known)) * math.log(1 + total)
        avg = sum(d.lengths[i] for d, i in pieces) / total
        wscore = np.zeros(total)
        bm25 = np.zeros(total)
        for k, (d, i) in enumerate(pieces):
            c, have, sc = d.terms[i], 0.0, 0.0
            for t in known:
                n = c.get(t, 0)
                if n:
                    have += idf[t]
                    sc += idf[t] * n * (K1 + 1) / (n + K1 * (1 - B + B * d.lengths[i] / avg))
            wscore[k] = have / weight if weight > 0 else 0
            bm25[k] = sc
        meaning = np.zeros(total)
        mixed = False
        q = self._embed([question], query=True)
        if q is not None and len(q):
            mixed = True
            qv = q[0]
            for k, (d, i) in enumerate(pieces):
                v = d.vecs[i]
                if v is not None and d.model == MODEL and len(v) == len(qv):
                    meaning[k] = min(1.0, max(0.0, (float(v @ qv) - COSINE_LOW) / (COSINE_HIGH - COSINE_LOW)))
        cand = list(dict.fromkeys([int(i) for i in np.argsort(-bm25)[:CANDIDATES] if bm25[i] > 0] +
                                  ([int(i) for i in np.argsort(-meaning)[:CANDIDATES] if meaning[i] > 0] if mixed else [])))
        hits = []
        for k in cand:
            d, i = pieces[k]
            has_meaning = mixed and d.vecs[i] is not None and d.model == MODEL
            score = WORD_WEIGHT * wscore[k] + (1 - WORD_WEIGHT) * meaning[k] if has_meaning else wscore[k]
            if score >= (MIXED_FLOOR if mixed else WORDS_FLOOR):
                hits.append({"doc": d, "piece": i, "score": float(score), "words": float(wscore[k]), "meaning": float(meaning[k])})
        hits.sort(key=lambda h: (-h["score"], h["doc"].path.lower()))
        per, out = {}, []
        for h in hits:
            key = h["doc"].path.lower()
            if per.get(key, 0) >= per_document:
                continue
            per[key] = per.get(key, 0) + 1
            out.append(h)
            if len(out) >= most:
                break
        texts: dict[str, list[dict]] = {}
        result = []
        for h in out:
            d = h["doc"]
            if d.path not in texts:
                texts[d.path] = self._text_of(d.path)
            stored = texts[d.path]
            p = stored[h["piece"]] if h["piece"] < len(stored) else {"page": 1, "text": ""}
            result.append({"path": d.path, "page": p.get("page", 1), "pages": d.pages, "score": round(h["score"], 3),
                           "words": round(h["words"], 3), "meaning": round(h["meaning"], 3), "text": p.get("text", "")})
        return result, mixed

    # ---------- what the screens show ----------
    def progress(self) -> tuple[bool, int, int]:
        return self.state["phase"] in ("scanning", "indexing"), self.state["done"], self.state["total"]

    def info(self) -> dict:
        with self.lock:
            docs = list(self.docs.values())
        counts = {"ready": 0, "empty": 0, "failed": 0}
        pieces = 0
        for d in docs:
            counts[d.state] = counts.get(d.state, 0) + 1
            pieces += len(d.terms)
        excluded = self.excluded
        waiting = sum(1 for p in self.files if p.lower() not in excluded and p.lower() not in self.docs)
        per_folder = []
        for f in self.folders:
            mine = [d for d in docs if contains(f, d.path)]
            per_folder.append({"path": f, "missing": not os.path.exists(f), "file": os.path.isfile(f),
                               "files": sum(1 for d in mine if d.state == "ready"), "pieces": sum(len(d.terms) for d in mine),
                               "failed": sum(1 for d in mine if d.state == "failed"),
                               "reading": self.state["phase"] == "indexing" and contains(f, self.state["current"] or "?")})
        s = self.state
        eta = None
        if s["phase"] == "indexing" and s["done"] > 0:
            eta = (time.time() - s["started"]) / s["done"] * (s["total"] - s["done"])
        return {"type": "knowledge_state", "folders": per_folder, "documents": counts["ready"], "pieces": pieces,
                "empty": counts["empty"], "failed": counts["failed"], "waiting": waiting, "excluded": len(excluded),
                "phase": s["phase"], "wait": s["wait"], "done": s["done"], "total": s["total"],
                "current": os.path.basename(s["current"]) if s["current"] else "", "current_pieces": s["current_pieces"],
                "eta": eta, "last": s["last"], "speed": self.kcfg.get("speed", "normal"), "ocr": self.kcfg.get("ocr", True),
                "paused": bool(self.kcfg.get("paused"))}

    def _report(self, now: bool = False):
        if not now and time.time() - self._last_report < 0.5:
            return
        self._last_report = time.time()
        try:
            self.core.send_threadsafe(self.info())
        except Exception:
            pass

    def list_files(self, text: str = "", filt: str = "all", most: int = 200) -> dict:
        """The files of the folders with how each one is (ready, empty, failed, waiting, excluded), those with text in
        their path, and how many there are of each."""
        from .memory import plain
        excluded = self.excluded
        rows = []
        for p in sorted(self.files, key=lambda x: x.lower()):
            d = self.docs.get(p.lower())
            st = "excluded" if p.lower() in excluded else d.state if d else "waiting"
            rows.append({"path": p, "state": st, "pages": d.pages if d else 0, "pieces": len(d.terms) if d else 0,
                         "error": d.error if d else "", "ocr": d.ocr if d else False, "size": self.files[p][0]})
        counts = {k: 0 for k in ("all", "ready", "empty", "failed", "waiting", "excluded")}
        for r in rows:
            counts["all"] += 1
            counts[r["state"]] = counts.get(r["state"], 0) + 1
        q = plain(text).strip()
        shown = [r for r in rows if (filt == "all" or r["state"] == filt) and (not q or q in plain(r["path"]))]
        return {"type": "knowledge_files", "items": shown[:most], "count": len(shown), "counts": counts, "text": text, "filter": filt}


def _game_on_screen() -> bool:
    """A game (or anything) covering a whole monitor with the graphics card busy: reading waits. A film doesn't stop it
    (the card is barely busy). Echo's own full screen doesn't count."""
    try:
        from .tools import desktop as D
        import ctypes
        hwnd = D.u32.GetForegroundWindow()
        if not hwnd or D._pid(hwnd) in D._echo_pids():
            return False
        r = D.frame(hwnd)
        mon = D.u32.MonitorFromWindow(hwnd, 2)
        mi = D.MONITORINFO(ctypes.sizeof(D.MONITORINFO))
        D.u32.GetMonitorInfoW(mon, ctypes.byref(mi))
        m = mi.rcMonitor
        if (r.left, r.top, r.right, r.bottom) != (m.left, m.top, m.right, m.bottom):
            return False
        return _gpu_busy() > 60
    except Exception:
        return False


_gpu = {"t": 0.0, "v": 0}


def _gpu_busy() -> int:
    if time.time() - _gpu["t"] > 10:
        import subprocess
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"], capture_output=True,
                                 text=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
            _gpu["v"] = int(out.splitlines()[0]) if out else 0
        except Exception:
            _gpu["v"] = 0
        _gpu["t"] = time.time()
    return _gpu["v"]
