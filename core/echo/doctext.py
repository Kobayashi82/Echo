"""The text of a document, for reading it to the model (tools/files.py) and for indexing by meaning (knowledge.py).

Plain text and code in any common encoding, Word (docx), OpenDocument (odt), PowerPoint (pptx), Excel (xlsx), PDF (pypdf),
RTF, HTML (its readable text) and images (Windows' OCR, tools/desktop.py). Nothing is run or opened by a program.
"""
from __future__ import annotations

import html
import logging
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

LOG = logging.getLogger("echo")

TEXT = {".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".log", ".ini", ".cfg", ".conf", ".toml", ".yaml", ".yml", ".json",
        ".xml", ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".css", ".c", ".h", ".cpp", ".hpp", ".cs", ".java", ".kt", ".go",
        ".rs", ".rb", ".php", ".lua", ".sh", ".ps1", ".bat", ".cmd", ".sql", ".srt", ".vtt", ".tex", ".gd", ".swift", ".dart"}
HTML = {".html", ".htm", ".xhtml"}
OFFICE = {".docx", ".odt", ".pptx", ".xlsx", ".ods"}
IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}
READABLE = TEXT | HTML | OFFICE | IMAGES | {".pdf", ".rtf"}
MAX_BYTES = 30 * 1024 * 1024          # bigger files: not read (a log of gigabytes, a video renamed)


class Unreadable(Exception):
    """Why a file can't be read, in words for the model."""


def extract(path: str | Path, ocr: bool = True) -> str:
    p = Path(path)
    ext = p.suffix.lower()
    if not p.is_file():
        raise Unreadable("it doesn't exist or is a folder")
    if p.stat().st_size > MAX_BYTES:
        raise Unreadable(f"it is too big ({p.stat().st_size / 2**20:.0f} MB)")
    if ext in TEXT:
        return _decode(p.read_bytes())
    if ext in HTML:
        return _html(_decode(p.read_bytes()))
    if ext == ".pdf":
        return _pdf(p)
    if ext == ".docx":
        return _ooxml(p, "word/document.xml", "p", "t")
    if ext == ".pptx":
        return _pptx(p)
    if ext == ".xlsx":
        return _xlsx(p)
    if ext in (".odt", ".ods"):
        return _odf(p)
    if ext == ".rtf":
        return _rtf(_decode(p.read_bytes()))
    if ext in IMAGES:
        if not ocr:
            raise Unreadable("it is an image")
        from .tools.desktop import ocr_file
        return ocr_file(p)
    raise Unreadable(f"Echo can't read {ext or 'extensionless'} files")


def _decode(b: bytes) -> str:
    if b.startswith((b"\xff\xfe", b"\xfe\xff")):
        return b.decode("utf-16", "replace")
    if b"\x00" in b[:4000]:
        raise Unreadable("it is a binary file")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode("latin-1", "replace")


def _html(text: str) -> str:
    try:
        import trafilatura
        got = trafilatura.extract(text, include_comments=False, favor_recall=True)
        if got:
            return got
    except Exception:
        pass
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    return html.unescape(re.sub(r"\s*\n\s*", "\n", re.sub(r"<[^>]+>", " ", text))).strip()


def _pdf(p: Path) -> str:
    from pypdf import PdfReader
    try:
        r = PdfReader(str(p))
        if r.is_encrypted:
            try:
                r.decrypt("")
            except Exception:
                raise Unreadable("the PDF has a password")
        pages = []
        for i, page in enumerate(r.pages):
            t = (page.extract_text() or "").strip()
            if t:
                pages.append(f"[page {i + 1}]\n{t}")
    except Unreadable:
        raise
    except Exception as e:
        raise Unreadable(f"the PDF couldn't be read ({e})")
    if not pages:
        pages = _pdf_ocr(p)
    if not pages:
        raise Unreadable("the PDF has no text, and its pictures have none that can be read")
    return "\n\n".join(pages)


def _pdf_ocr(p: Path, most: int = 12) -> list[str]:
    """A scanned PDF: Windows' own PDF renderer draws the first pages and Windows' OCR reads them."""
    from .tools.desktop import ocr_pdf
    try:
        return ocr_pdf(p, most)
    except Exception as e:
        LOG.info("pdf ocr: %s", e)
        return []


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _ooxml(p: Path, member: str, para: str, run: str) -> str:
    with zipfile.ZipFile(p) as z:
        root = ET.fromstring(z.read(member))
    out = []
    for el in root.iter():
        if _local(el.tag) == para:
            t = "".join(x.text or "" for x in el.iter() if _local(x.tag) == run)
            if t.strip():
                out.append(t)
    return "\n".join(out)


def _pptx(p: Path) -> str:
    with zipfile.ZipFile(p) as z:
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)), key=lambda n: int(re.findall(r"\d+", n)[-1]))
        out = []
        for i, n in enumerate(slides):
            root = ET.fromstring(z.read(n))
            lines = ["".join(x.text or "" for x in para.iter() if _local(x.tag) == "t") for para in root.iter() if _local(para.tag) == "p"]
            lines = [x for x in lines if x.strip()]
            if lines:
                out.append(f"[slide {i + 1}]\n" + "\n".join(lines))
    return "\n\n".join(out)


def _xlsx(p: Path) -> str:
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")):
                shared.append("".join(x.text or "" for x in si.iter() if _local(x.tag) == "t"))
        titles = []
        if "xl/workbook.xml" in names:
            titles = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).iter() if _local(s.tag) == "sheet"]
        sheets = sorted((n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)), key=lambda n: int(re.findall(r"\d+", n)[-1]))
        out = []
        for i, n in enumerate(sheets):
            rows = []
            for row in ET.fromstring(z.read(n)).iter():
                if _local(row.tag) != "row":
                    continue
                cells = []
                for c in row:
                    if _local(c.tag) != "c":
                        continue
                    v = next((x.text for x in c.iter() if _local(x.tag) in ("v", "t")), None) or ""
                    if c.get("t") == "s" and v.isdigit() and int(v) < len(shared):
                        v = shared[int(v)]
                    cells.append(v)
                if any(x.strip() for x in cells):
                    rows.append("\t".join(cells))
            if rows:
                out.append(f"[sheet {titles[i] if i < len(titles) else i + 1}]\n" + "\n".join(rows))
    return "\n\n".join(out)


def _odf(p: Path) -> str:
    with zipfile.ZipFile(p) as z:
        root = ET.fromstring(z.read("content.xml"))
    out = []
    for el in root.iter():
        if _local(el.tag) in ("p", "h"):
            t = "".join(el.itertext())
            if t.strip():
                out.append(t)
    return "\n".join(out)


def _rtf(t: str) -> str:
    t = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes([int(m[1], 16)]).decode("cp1252", "replace"), t)
    t = re.sub(r"\\par[d]?\b", "\n", t)
    t = re.sub(r"\{\\\*[^{}]*\}|\\[a-z]+-?\d* ?|[{}]", "", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()
