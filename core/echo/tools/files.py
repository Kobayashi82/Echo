"""Files: finding them with Windows' search index (what the Start menu and Explorer search use), opening and reading them.

Built like K-Desktop's FileSearch (stage 8.2), which was measured on this user's PC:
- The index answers in milliseconds, by name and by content, best match first (its own rank), but only where Windows
  indexes. So the user's usual folders (Downloads is on D: here) are also walked by name for a moment, shallow first,
  never inside programs' folders, caches or version control.
- The index keeps its dates in UTC; a file «arrived» at the later of created and modified (a download keeps an old
  modified date).
- Kinds go by extension (pdf, word, spreadsheet…), a folder can be named (downloads, documents…) or given as a path.
- The last list is kept for 15 minutes, so «abre el segundo» or «léeme ese» work after a search.
- Programs, scripts and shortcuts are never opened, only shown in their folder.
"""
from __future__ import annotations

import ctypes
import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

LOG = logging.getLogger("echo")
SKIPPED = {"node_modules", ".git", ".svn", ".hg", ".vs", ".idea", ".vscode", "bin", "obj", "__pycache__", ".venv", "venv",
           "site-packages", "$recycle.bin", "system volume information", "appdata", "programdata", "packages", "pkgs",
           "miniconda3", "anaconda3", "miniforge3", "scoop", "vcpkg", "program files", "program files (x86)", "windows",
           ".cache", "temp", "tmp"}
# the same, for a whole path (used by knowledge.py too)
JUNK = re.compile(r"\\(" + "|".join(re.escape(x) for x in SKIPPED) + r"|\.[^\\]+)\\", re.I)
JUNK_SQL = ["/AppData/", "/ProgramData/", "/node_modules/", "/.git/", "/site-packages/", "/__pycache__/", "/.venv/", "/$Recycle",
            "/Windows/", "/Program Files", "/.cache/", "/.vscode/"]


def _set(exts: str) -> set[str]:
    return set(exts.split())


KINDS = {
    "document": _set(".pdf .doc .docx .odt .rtf .txt .md .xls .xlsx .xlsm .ods .csv .ppt .pptx .odp .epub"),
    "pdf": _set(".pdf"),
    "word": _set(".doc .docx .odt .rtf"),
    "spreadsheet": _set(".xls .xlsx .xlsm .ods .csv"),
    "presentation": _set(".ppt .pptx .odp"),
    "text": _set(".txt .md .log .json .xml .ini .csv"),
    "picture": _set(".jpg .jpeg .png .gif .bmp .webp .heic .heif .tif .tiff .svg .raw .cr2 .nef .arw .dng .psd"),
    "video": _set(".mp4 .mkv .avi .mov .wmv .webm .m4v .mpg .mpeg .flv .ts"),
    "music": _set(".mp3 .flac .wav .ogg .m4a .aac .opus .wma .alac .aiff"),
    "archive": _set(".zip .rar .7z .tar .gz .bz2 .xz .iso"),
    "program": _set(".exe .msi .msix .appx"),
}
# what opening would run instead of showing: never opened, only shown in its folder (the AI does not run things)
RUNS = _set(".exe .com .bat .cmd .ps1 .psm1 .vbs .vbe .js .jse .wsf .wsh .msi .msp .msix .appx .appxbundle .scr .pif .lnk .url "
            ".reg .hta .cpl .jar .appref-ms .application .gadget .inf .sys .dll .ocx .scf .library-ms .settingcontent-ms .py .pyw .sh")
LIST_LIFE = 15 * 60
SHOWN = 8
LAST: dict = {"items": [], "t": 0}

# the user's usual folders, by the names the model is given (Windows' known folders: where the user moved them)
FOLDER_IDS = {"desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "downloads": "374DE290-123F-4565-9164-39C4925E467B",
              "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7", "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
              "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC", "music": "4BD8D571-6D19-48D3-BE97-422220080E43"}
FOLDER_ALIASES = {"escritorio": "desktop", "descargas": "downloads", "download": "downloads", "documentos": "documents",
                  "imagenes": "pictures", "fotos": "pictures", "photos": "pictures", "videos": "videos", "musica": "music"}


def known_folder(name: str) -> str | None:
    """The folder a name means: one of FOLDER_IDS (or its Spanish name) or an existing full path; None otherwise."""
    from ..memory import plain
    if not name or not name.strip():
        return None
    clean = name.strip().strip('"\'')
    if re.match(r"^[a-zA-Z]:[\\/]", clean) and os.path.isdir(clean):
        return clean
    key = plain(clean).strip()
    key = FOLDER_ALIASES.get(key, key)
    if key not in FOLDER_IDS:
        return None
    guid = uuid.UUID(FOLDER_IDS[key])
    buf = ctypes.c_wchar_p()
    try:
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(ctypes.c_buffer(guid.bytes_le, 16)), 0, None, ctypes.byref(buf)) == 0:
            path = buf.value
            ctypes.windll.ole32.CoTaskMemFree(buf)
            if path and os.path.isdir(path):
                return path
    except OSError:
        pass
    return None


def usual_folders() -> list[str]:
    out = []
    for n in FOLDER_IDS:
        p = known_folder(n)
        if p and p.lower() not in (x.lower() for x in out):
            out.append(p)
    return out


def _words(query: str) -> list[str]:
    """The words that count: articles and «file», «documento»… out; two letters only if digits."""
    from ..memory import plain
    stop = {"el", "la", "los", "las", "de", "del", "un", "una", "mi", "mis", "que", "en", "y", "the", "a", "an", "of", "my", "and",
            "archivo", "archivos", "fichero", "ficheros", "documento", "documentos", "file", "files", "document", "carpeta",
            "folder", "con", "por", "para", "sobre", "about", "with", "for"}
    out = []
    for w in re.findall(r"[\w.\-]+", query.lower()):
        p = plain(w)
        if p in stop or (len(p) <= 2 and not p.isdigit()):
            continue
        if p not in out:
            out.append(p)
    return out[:6]


def _sql_text(s: str) -> str:
    return s.replace("'", "''").replace('"', "")


def _utc_to_local(v) -> float:
    """The index's dates are UTC without saying so."""
    if isinstance(v, datetime):
        return (v if v.tzinfo else v.replace(tzinfo=timezone.utc)).timestamp()
    return 0.0


def _index_search(words: list[str], kind: str, scope: str | None, days: int, newest: bool) -> list[dict]:
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()
    cn = comtypes.client.CreateObject("ADODB.Connection")
    cn.Open("Provider=Search.CollatorDSO;Extended Properties='Application=Windows';")
    where = [f"SCOPE='file:{_sql_text((scope or '').replace(chr(92), '/'))}'"] + [f"NOT System.ItemUrl LIKE '%{j}%'" for j in JUNK_SQL]
    if words:
        names = " OR ".join(f'"{_sql_text(w)}*"' for w in words)
        where.append(f"(FREETEXT(*, '{_sql_text(' '.join(words))}') OR CONTAINS(System.FileName, '{names}'))")
    if kind == "folder":
        where.append("System.ItemType = 'Directory'")
    elif _exts(kind):
        where.append("(" + " OR ".join(f"System.ItemType = '{_sql_text(e)}'" for e in sorted(_exts(kind))) + ")")
    if days:
        since = datetime.fromtimestamp(time.time() - days * 86400, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        where.append(f"System.DateModified >= '{since}'")
    order = "System.Search.Rank DESC" if words and not newest else "System.DateModified DESC"
    q = (f"SELECT TOP 80 System.ItemUrl, System.DateModified, System.DateCreated, System.ItemType FROM SystemIndex "
         f"WHERE {' AND '.join(where)} ORDER BY {order}")
    rs = comtypes.client.CreateObject("ADODB.Recordset")
    rs.Open(q, cn)
    out = []
    try:
        while not rs.EOF:
            url = rs.Fields.Item(0).Value or ""          # file:C:/Users/… (the display path is translated: C:\Usuarios)
            path = unquote(url[5:]).replace("/", "\\") if url.startswith("file:") else ""
            if path:
                when = max(_utc_to_local(rs.Fields.Item(1).Value), _utc_to_local(rs.Fields.Item(2).Value))
                out.append({"path": path, "when": when, "folder": rs.Fields.Item(3).Value == "Directory", "index": True})
            rs.MoveNext()
    finally:
        rs.Close()
        cn.Close()
    return out


def _walk_search(words: list[str], kind: str, roots: list[str], days: int, budget: float = 2.5, depth: int = 5) -> list[dict]:
    """By name, through the folders, shallow first, for a couple of seconds and 40 000 entries at most."""
    from ..memory import plain
    since = time.time() - days * 86400 if days else 0
    end, seen, out = time.time() + budget, 0, []
    level = [(r, 0) for r in roots]
    while level and time.time() < end and seen < 40_000:
        nxt = []
        for folder, d in level:
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for e in entries:
                seen += 1
                isdir = e.is_dir(follow_symlinks=False)
                if isdir and (e.name.lower() in SKIPPED or e.name.startswith(".")):
                    continue
                if isdir and d + 1 < depth:
                    nxt.append((e.path, d + 1))
                pn = plain(e.name)
                if words and not all(w in pn for w in words):
                    continue
                if kind == "folder" and not isdir or _exts(kind) and (isdir or os.path.splitext(e.name)[1].lower() not in _exts(kind)):
                    continue
                try:
                    st = e.stat()
                except OSError:
                    continue
                when = max(st.st_mtime, getattr(st, "st_birthtime", st.st_ctime))
                if since and when < since:
                    continue
                out.append({"path": e.path, "when": when, "folder": isdir, "index": False})
            if time.time() > end:
                break
        level = nxt
    return out


def _exts(kind: str) -> set[str] | None:
    """A kind's extensions; «.pdf» is its own kind."""
    return KINDS.get(kind) or ({kind.lower()} if kind.startswith(".") else None)


def _describe(p: str, when: float | None = None) -> str:
    try:
        st = os.stat(p)
        day = datetime.fromtimestamp(when or max(st.st_mtime, st.st_ctime)).strftime("%d %b %Y %H:%M")
        if os.path.isdir(p):
            return f"{Path(p).name} (folder, in {Path(p).parent}, {day})"
        size = st.st_size
        s = f"{size / 2**20:.1f} MB" if size >= 2**20 else f"{max(1, size // 1024)} KB"
        return f"{Path(p).name} ({s}, in {Path(p).parent}, {day})"
    except OSError:
        return Path(p).name


def search(query: str, kind: str = "any", folder: str = "", days: int = 0, newest: bool = False) -> tuple[list[dict], str]:
    """The best matches, best first (newest first when asked or without words). (items, problem)."""
    from ..memory import plain
    words = _words(query)
    scope = known_folder(folder) if folder else None
    if folder and not scope:
        return [], f"No folder called '{folder}' (use desktop, downloads, documents, pictures, videos, music or a full path)."
    found: list[dict] = []
    try:
        found = _index_search(words, kind, scope, days, newest)
    except Exception as e:
        LOG.info("files: index search failed (%s)", e)
    found += _walk_search(words, kind, [scope] if scope else usual_folders(), days)
    best: dict[str, dict] = {}
    for f in found:
        if JUNK.search(f["path"] + "\\") or not os.path.exists(f["path"]):
            continue
        best.setdefault(f["path"].lower(), f)
    items = list(best.values())
    if words and not newest:
        # the name saying it first (all words, then some), the index's rank after that, then the newest
        named = lambda f: sum(w in plain(Path(f["path"]).name) for w in words)
        rank = {id(f): i for i, f in enumerate(found)}
        items.sort(key=lambda f: (-named(f), rank.get(id(f), 999), -f["when"]))
    else:
        items.sort(key=lambda f: -f["when"])
    return items[:SHOWN], ""


def find_files(args, ctx):
    from . import fail, ok
    kind = args.get("kind", "any")
    if args.get("extension"):
        kind = "." + args["extension"].lower().lstrip(".")
    q, folder, days = args.get("query", ""), args.get("folder", ""), int(args.get("days") or 0)
    newest = bool(args.get("newest"))
    if not _words(q) and kind == "any" and not days and not folder and not newest:
        return fail("Say what to look for: words of its name or content, a kind, a folder or how recent.")
    items, problem = search(q, kind, folder, days, newest)
    if problem:
        return fail(problem)
    paths = [f["path"] for f in items]
    LAST.update(items=paths, t=time.time())
    if not items:
        return ok("No files found for that. Tell the user; they may give other words, a kind or a folder.")
    lines = [f"{i + 1}. {_describe(f['path'], f['when'])}" for i, f in enumerate(items)]
    order = "newest first" if newest or not _words(q) else "best matches first"
    return ok(f"Found, {order}. To open or read one, pass its number:\n" + "\n".join(lines), items=paths)


def resolve(which: str) -> tuple[str | None, str]:
    """A file from what the model says: a number of the last list, a full path, or words of its name (the last list
    first, then a search). (path, problem)."""
    from ..memory import plain
    w = (which or "").strip().strip('"')
    items = LAST["items"] if time.time() - LAST["t"] < LIST_LIFE else []
    ordinals = {"primero": 1, "primer": 1, "first": 1, "segundo": 2, "second": 2, "tercero": 3, "tercer": 3, "third": 3,
                "cuarto": 4, "fourth": 4, "quinto": 5, "fifth": 5, "ultimo": len(items), "last": len(items)}
    n = int(w) if w.isdigit() else ordinals.get(plain(w).split(" ")[-1] if w else "", 0)
    if n and items:
        return (items[n - 1], "") if 1 <= n <= len(items) else (None, f"The last list has {len(items)} files.")
    p = os.path.expandvars(os.path.expanduser(w))
    if re.match(r"^[a-zA-Z]:[\\/]", p) and os.path.exists(p):
        return p, ""
    if not w:
        return (items[0], "") if len(items) == 1 else (None, "Say which file.")
    ws = [plain(x) for x in _words(w)]
    if not ws:
        return None, "Say which file (its number in the last list, or words of its name)." if items else "Use find_files first."
    hits = [x for x in items if ws and all(t in plain(Path(x).name) for t in ws)]
    if hits:
        return hits[0], ""
    found = [f["path"] for f in search(w)[0]]
    if len(found) == 1 or (found and ws and all(t in plain(Path(found[0]).name) for t in ws)):
        return found[0], ""
    if found:
        LAST.update(items=found[:8], t=time.time())
        return None, "Several files match: " + "; ".join(f"{i + 1}. {_describe(x)}" for i, x in enumerate(found[:8])) + \
            ". Ask the user which one (then pass its number)."
    return None, f"No file matches '{which}'. Use find_files first."


def open_file(args, ctx):
    from . import fail, ok
    path, problem = resolve(args.get("which", ""))
    if not path:
        return fail(problem)
    if args.get("show_in_folder"):
        import subprocess
        subprocess.Popen(["explorer", "/select,", path])
        return ok(f"Showed {Path(path).name} in its folder ({Path(path).parent}).")
    if Path(path).suffix.lower() in RUNS:
        return fail(f"{Path(path).name} is a program or script: Echo doesn't run those from here. Offer to show it in its folder.")
    os.startfile(path)
    return ok(f"Opened {Path(path).name}" + (" (folder)" if os.path.isdir(path) else "") + ".")


PART = 3500


def read_file(args, ctx):
    from . import fail, ok
    from ..doctext import Unreadable, extract
    path, problem = resolve(args.get("which", ""))
    if not path:
        return fail(problem)
    if os.path.isdir(path):
        names = sorted(os.listdir(path))[:60]
        return ok(f"{path} is a folder with {len(os.listdir(path))} items: " + ", ".join(names))
    try:
        text = extract(path).strip()
    except Unreadable as e:
        return fail(f"Can't read {Path(path).name}: {e}.")
    except Exception as e:
        return fail(f"Couldn't read {Path(path).name} ({e}).")
    if not text:
        return fail(f"{Path(path).name} has no text.")
    parts = max(1, -(-len(text) // PART))
    k = min(max(1, int(args.get("part") or 1)), parts)
    body = text[(k - 1) * PART:k * PART]
    more = f" Part {k} of {parts}; call read_file again with part={k + 1} for more." if parts > 1 and k < parts else ""
    return ok(f"Text of {Path(path).name} ({len(text)} characters).{more}\n" + body)
