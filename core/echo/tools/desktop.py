"""The Windows desktop for her tools: the window you are working in (never Echo's own), screenshots, Windows' own OCR,
the clipboard and a few keys (copy, paste, undo). Plain Win32 through ctypes and WinRT (Windows.Media.Ocr); nothing
runs in the background.

Coordinates are physical pixels: each call makes its thread DPI-aware first.
"""
from __future__ import annotations

import asyncio
import ctypes
import ctypes.wintypes as W
import logging
import os
import struct
import time
import zlib
from pathlib import Path

LOG = logging.getLogger("echo")
u32 = ctypes.WinDLL("user32", use_last_error=True)
g32 = ctypes.WinDLL("gdi32")
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwm = ctypes.WinDLL("dwmapi")

u32.GetForegroundWindow.restype = W.HWND
u32.GetWindow.restype = W.HWND
u32.GetWindow.argtypes = [W.HWND, W.UINT]
u32.GetTopWindow.restype = W.HWND
u32.GetDC.restype = W.HDC
u32.GetDC.argtypes = [W.HWND]
u32.ReleaseDC.argtypes = [W.HWND, W.HDC]
u32.MonitorFromWindow.restype = W.HMONITOR
u32.MonitorFromWindow.argtypes = [W.HWND, W.DWORD]
u32.PrintWindow.argtypes = [W.HWND, W.HDC, W.UINT]
u32.GetClipboardData.restype = W.HANDLE
u32.SetClipboardData.restype = W.HANDLE
u32.SetClipboardData.argtypes = [W.UINT, W.HANDLE]
u32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
u32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
k32.GlobalAlloc.restype = W.HGLOBAL
k32.GlobalAlloc.argtypes = [W.UINT, ctypes.c_size_t]
k32.GlobalLock.restype = ctypes.c_void_p
k32.GlobalLock.argtypes = [W.HGLOBAL]
k32.GlobalUnlock.argtypes = [W.HGLOBAL]
g32.CreateCompatibleDC.restype = W.HDC
g32.CreateCompatibleDC.argtypes = [W.HDC]
g32.CreateCompatibleBitmap.restype = W.HBITMAP
g32.CreateCompatibleBitmap.argtypes = [W.HDC, ctypes.c_int, ctypes.c_int]
g32.SelectObject.restype = W.HGDIOBJ
g32.SelectObject.argtypes = [W.HDC, W.HGDIOBJ]
g32.DeleteObject.argtypes = [W.HGDIOBJ]
g32.DeleteDC.argtypes = [W.HDC]
g32.BitBlt.argtypes = [W.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HDC, ctypes.c_int, ctypes.c_int, W.DWORD]
g32.GetDIBits.argtypes = [W.HDC, W.HBITMAP, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT]

CF_UNICODETEXT = 13
GW_HWNDNEXT = 2
SKIP_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW", "NotifyIconOverflowWindow",
                "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow", "TopLevelWindowForOverflowXamlIsland"}


def _dpi():
    u32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))      # per-monitor v2: real pixels


class RECT(ctypes.Structure):
    _fields_ = [("left", W.LONG), ("top", W.LONG), ("right", W.LONG), ("bottom", W.LONG)]


# ======================================================================= windows
def _echo_pids() -> set[int]:
    """Echo's own processes (this core and its app), whose windows are never «the window you are in»."""
    import psutil
    from ..config import ROOT
    root = str(ROOT).lower()
    pids = {os.getpid()}
    for p in psutil.process_iter(["pid", "name", "exe"]):
        try:
            if (p.info["name"] or "").lower() == "electron.exe" and (p.info["exe"] or "").lower().startswith(root):
                pids.add(p.info["pid"])
        except Exception:
            pass
    return pids


def _pid(hwnd) -> int:
    pid = W.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def title(hwnd) -> str:
    n = u32.GetWindowTextLengthW(hwnd)
    b = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(hwnd, b, n + 1)
    return b.value


def _class(hwnd) -> str:
    b = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(hwnd, b, 256)
    return b.value


def _cloaked(hwnd) -> bool:
    v = W.DWORD()
    dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(v), ctypes.sizeof(v))     # DWMWA_CLOAKED (other desktops, hidden UWP)
    return bool(v.value)


def frame(hwnd) -> RECT:
    """The window as it looks (without the invisible resize borders)."""
    r = RECT()
    if dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:     # DWMWA_EXTENDED_FRAME_BOUNDS
        u32.GetWindowRect(hwnd, ctypes.byref(r))
    return r


def _usable(hwnd, mine: set[int]) -> bool:
    if not u32.IsWindowVisible(hwnd) or u32.IsIconic(hwnd) or _cloaked(hwnd):
        return False
    if _class(hwnd) in SKIP_CLASSES or not title(hwnd).strip():
        return False
    if u32.GetWindowLongW(hwnd, -20) & 0x80:            # WS_EX_TOOLWINDOW: palettes, tooltips
        return False
    r = frame(hwnd)
    if r.right - r.left < 80 or r.bottom - r.top < 60:
        return False
    return _pid(hwnd) not in mine


def user_window():
    """The window you are working in: the one in front, or, if that is Echo's, the next one down."""
    _dpi()
    mine = _echo_pids()
    fg = u32.GetForegroundWindow()
    if fg and _usable(fg, mine):
        return fg
    h = u32.GetTopWindow(None)
    while h:
        if _usable(h, mine):
            return h
        h = u32.GetWindow(h, GW_HWNDNEXT)
    return None


def app_name(hwnd) -> str:
    import psutil
    try:
        return psutil.Process(_pid(hwnd)).name().removesuffix(".exe")
    except Exception:
        return ""


def focus(hwnd) -> bool:
    """Brings the window to the front (Windows only lets the foreground process do that: an Alt tap unlocks it)."""
    if u32.GetForegroundWindow() == hwnd:
        return True
    u32.keybd_event(0x12, 0, 0, 0)
    u32.keybd_event(0x12, 0, 2, 0)
    u32.SetForegroundWindow(hwnd)
    for _ in range(10):
        if u32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.03)
    return False


# ======================================================================= screenshots
class BIH(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD), ("biBitCount", W.WORD),
                ("biCompression", W.DWORD), ("biSizeImage", W.DWORD), ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG),
                ("biClrUsed", W.DWORD), ("biClrImportant", W.DWORD)]


def _grab(w: int, h: int, draw) -> bytes:
    """BGRA pixels, top row first, of what draw(memory_dc) paints."""
    sdc = u32.GetDC(None)
    mdc = g32.CreateCompatibleDC(sdc)
    bmp = g32.CreateCompatibleBitmap(sdc, w, h)
    old = g32.SelectObject(mdc, bmp)
    try:
        draw(mdc, sdc)
        bi = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        g32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        return buf.raw
    finally:
        g32.SelectObject(mdc, old)
        g32.DeleteObject(bmp)
        g32.DeleteDC(mdc)
        u32.ReleaseDC(None, sdc)


def _opaque(px: bytes) -> bytes:
    """GDI leaves alpha at 0: make every pixel opaque."""
    import numpy as np
    a = np.frombuffer(px, np.uint8).reshape(-1, 4).copy()
    a[:, 3] = 255
    return a.tobytes()


def capture_area(x: int, y: int, w: int, h: int) -> tuple[int, int, bytes]:
    """What the screen shows there (windows on top included)."""
    _dpi()
    return w, h, _opaque(_grab(w, h, lambda mdc, sdc: g32.BitBlt(mdc, 0, 0, w, h, sdc, x, y, 0x00CC0020 | 0x40000000)))


def capture_window(hwnd) -> tuple[int, int, bytes]:
    """The window itself, even if something covers it (PrintWindow with full content, as Alt+PrtScn); what the screen shows
    there if it can't draw itself."""
    _dpi()
    r, wr = frame(hwnd), RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(wr))
    W_, H_ = wr.right - wr.left, wr.bottom - wr.top
    px = _grab(W_, H_, lambda mdc, sdc: u32.PrintWindow(hwnd, mdc, 2))
    import numpy as np
    a = np.frombuffer(px, np.uint8).reshape(H_, W_, 4)
    ox, oy = r.left - wr.left, r.top - wr.top
    a = a[oy:oy + (r.bottom - r.top), ox:ox + (r.right - r.left)]
    if a.size == 0 or a[:, :, :3].max() == 0:                    # it drew nothing (some games, protected video)
        return capture_area(r.left, r.top, r.right - r.left, r.bottom - r.top)
    a = a.copy()
    a[:, :, 3] = 255
    return a.shape[1], a.shape[0], a.tobytes()


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", W.DWORD)]


def capture_monitor(hwnd=None) -> tuple[int, int, bytes]:
    """The whole monitor the window is on (the main one without a window)."""
    _dpi()
    mon = u32.MonitorFromWindow(hwnd, 2) if hwnd else u32.MonitorFromWindow(u32.GetDesktopWindow(), 1)
    mi = MONITORINFO(ctypes.sizeof(MONITORINFO))
    u32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcMonitor
    return capture_area(r.left, r.top, r.right - r.left, r.bottom - r.top)


def capture_all() -> tuple[int, int, bytes]:
    """Every monitor, as one picture."""
    _dpi()
    x, y, w, h = (u32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    return capture_area(x, y, w, h)


def png(w: int, h: int, bgra: bytes) -> bytes:
    """A PNG file of the pixels (RGB; zlib, no imaging library)."""
    import numpy as np
    a = np.frombuffer(bgra, np.uint8).reshape(h, w, 4)[:, :, [2, 1, 0]]
    raw = np.zeros((h, w * 3 + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, w * 3)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw.tobytes(), 6)) + chunk(b"IEND", b""))


# ======================================================================= OCR (Windows.Media.Ocr)
def _engine(lang: str | None = None):
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine
    if lang:
        for l in OcrEngine.available_recognizer_languages:
            if l.language_tag.lower().startswith(lang.lower()):
                return OcrEngine.try_create_from_language(Language(l.language_tag))
    return OcrEngine.try_create_from_user_profile_languages()


def _lines(result) -> str:
    """The recognised lines, top to bottom, with a blank line where a gap separates blocks of text."""
    out, last_bottom, last_h = [], None, 0
    for line in result.lines:
        words = list(line.words)
        if not words:
            continue
        top = min(w.bounding_rect.y for w in words)
        bottom = max(w.bounding_rect.y + w.bounding_rect.height for w in words)
        if last_bottom is not None and top - last_bottom > 1.2 * max(last_h, bottom - top):
            out.append("")
        out.append(line.text)
        last_bottom, last_h = bottom, bottom - top
    return "\n".join(out).strip()


def ocr(w: int, h: int, bgra: bytes) -> str:
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter
    cap = OcrEngine.max_image_dimension
    if max(w, h) > cap:                                    # too big for the engine: halve it until it fits
        import numpy as np
        a = np.frombuffer(bgra, np.uint8).reshape(h, w, 4)
        while max(a.shape[0], a.shape[1]) > cap:
            a = a[::2, ::2]
        h, w = a.shape[0], a.shape[1]
        bgra = np.ascontiguousarray(a).tobytes()
    dw = DataWriter()
    dw.write_bytes(bgra)
    sb = SoftwareBitmap.create_copy_from_buffer(dw.detach_buffer(), BitmapPixelFormat.BGRA8, w, h, BitmapAlphaMode.PREMULTIPLIED)
    eng = _engine()
    if eng is None:
        raise RuntimeError("Windows has no OCR language installed")

    async def go():
        return await eng.recognize_async(sb)
    return _lines(asyncio.run(go()))


def ocr_file(path: Path) -> str:
    """The text in a picture file."""
    text = ocr_bytes(Path(path).read_bytes())
    if not text:
        from ..doctext import Unreadable
        raise Unreadable("the picture has no text that can be read")
    return text


def ocr_bytes(data: bytes) -> str:
    """The text in an encoded picture (PNG, JPEG, BMP, GIF, TIFF…)."""
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapDecoder, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    async def go():
        stream = InMemoryRandomAccessStream()
        dw = DataWriter(stream.get_output_stream_at(0))
        dw.write_bytes(data)
        await dw.store_async()
        await dw.flush_async()
        dec = await BitmapDecoder.create_async(stream)
        sb = await dec.get_software_bitmap_async()
        sb = SoftwareBitmap.convert(sb, BitmapPixelFormat.BGRA8, BitmapAlphaMode.PREMULTIPLIED)
        eng = _engine()
        if eng is None:
            raise RuntimeError("Windows has no OCR language installed")
        return _lines(await eng.recognize_async(sb))
    return asyncio.run(go())


def ocr_pdf_pages(path: Path, pages: list[int] | None, most: int = 200) -> tuple[int, dict[int, str]]:
    """Scanned pages of a PDF read by the OCR: Windows' own PDF reader draws each one some 1600 pixels wide (about 190 dpi
    for an A4: enough for the OCR). pages: which (0-based); None: all of them. (the PDF's page count, {page: text})."""
    from winrt.windows.data.pdf import PdfDocument, PdfPageRenderOptions
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapDecoder, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage import StorageFile
    from winrt.windows.storage.streams import InMemoryRandomAccessStream

    async def go():
        f = await StorageFile.get_file_from_path_async(str(Path(path).resolve()))
        doc = await PdfDocument.load_from_file_async(f)
        eng = _engine()
        if eng is None:
            raise RuntimeError("Windows has no OCR language installed")
        n = doc.page_count
        out = {}
        for i in (pages if pages is not None else range(min(n, 2000)))[:most]:
            if i >= n:
                break
            page = doc.get_page(i)
            st = InMemoryRandomAccessStream()
            opt = PdfPageRenderOptions()
            opt.destination_width = int(min(1600, max(800, page.size.width * 2.2)))
            await page.render_to_stream_async(st, opt)
            dec = await BitmapDecoder.create_async(st)
            sb = SoftwareBitmap.convert(await dec.get_software_bitmap_async(), BitmapPixelFormat.BGRA8, BitmapAlphaMode.PREMULTIPLIED)
            t = _lines(await eng.recognize_async(sb))
            if t:
                out[i] = t
        return n, out
    return asyncio.run(go())


# ======================================================================= clipboard
def _open_clipboard() -> bool:
    for _ in range(20):                                    # another program may be holding it for a moment
        if u32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def clipboard_seq() -> int:
    return u32.GetClipboardSequenceNumber()


def get_clipboard() -> str | None:
    """Its text, or None if it holds no text (a picture, files…)."""
    if not _open_clipboard():
        raise RuntimeError("the clipboard is busy")
    try:
        h = u32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = k32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            k32.GlobalUnlock(h)
    finally:
        u32.CloseClipboard()


def get_clipboard_files() -> list[str]:
    """The files copied in the Explorer (CF_HDROP)."""
    if not _open_clipboard():
        return []
    try:
        h = u32.GetClipboardData(15)
        if not h:
            return []
        sh = ctypes.windll.shell32
        sh.DragQueryFileW.argtypes = [W.HANDLE, W.UINT, ctypes.c_wchar_p, W.UINT]
        n = sh.DragQueryFileW(h, 0xFFFFFFFF, None, 0)
        out = []
        for i in range(n):
            size = sh.DragQueryFileW(h, i, None, 0) + 1
            buf = ctypes.create_unicode_buffer(size)
            sh.DragQueryFileW(h, i, buf, size)
            out.append(buf.value)
        return out
    finally:
        u32.CloseClipboard()


def clipboard_kind() -> str:
    """«empty», «text» (text, maybe with its rich forms: putting the plain text back keeps what matters) or «other»
    (a picture, files: it can't be put back, so it is left alone)."""
    if not _open_clipboard():
        return "other"
    try:
        f, kinds = 0, set()
        while True:
            f = u32.EnumClipboardFormats(f)
            if not f:
                break
            kinds.add(f)
    finally:
        u32.CloseClipboard()
    if not kinds:
        return "empty"
    plain = {1, 7, 13, 16}                                   # text, OEM text, Unicode text, locale
    return "text" if 13 in kinds and all(k in plain or k >= 0xC000 for k in kinds) else "other"


def _saved():
    """What to put back on the clipboard afterwards: (kind, text)."""
    k = clipboard_kind()
    return k, get_clipboard() if k == "text" else None


def _restore(saved):
    kind, text = saved
    if kind == "text" and text is not None:
        set_clipboard(text)
    elif kind == "empty" and _open_clipboard():
        try:
            u32.EmptyClipboard()
        finally:
            u32.CloseClipboard()


def set_clipboard(text: str) -> None:
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    if not _open_clipboard():
        raise RuntimeError("the clipboard is busy")
    try:
        u32.EmptyClipboard()
        h = k32.GlobalAlloc(0x0002, size)                  # GMEM_MOVEABLE: the clipboard owns it from here
        p = k32.GlobalLock(h)
        ctypes.memmove(p, data, size)
        k32.GlobalUnlock(h)
        u32.SetClipboardData(CF_UNICODETEXT, h)
    finally:
        u32.CloseClipboard()


def set_clipboard_image(w: int, h: int, bgra: bytes) -> None:
    """The picture on the clipboard (CF_DIB, as Print Screen leaves it), to paste anywhere."""
    import numpy as np
    rows = np.frombuffer(bgra, np.uint8).reshape(h, w * 4)[::-1]          # a DIB goes bottom row first
    data = bytes(BIH(ctypes.sizeof(BIH), w, h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)) + rows.tobytes()
    if not _open_clipboard():
        raise RuntimeError("the clipboard is busy")
    try:
        u32.EmptyClipboard()
        hmem = k32.GlobalAlloc(0x0002, len(data))
        ptr = k32.GlobalLock(hmem)
        ctypes.memmove(ptr, data, len(data))
        k32.GlobalUnlock(hmem)
        u32.SetClipboardData(8, hmem)                         # CF_DIB
    finally:
        u32.CloseClipboard()


# ======================================================================= keys
def _modifiers_up(wait: float = 1.5):
    """Waits until you let go of Ctrl, Alt, Shift and Win (a hotkey just pressed would mix with ours)."""
    end = time.time() + wait
    while time.time() < end and any(u32.GetAsyncKeyState(k) & 0x8000 for k in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
        time.sleep(0.03)


def ctrl(key: str):
    """Ctrl + a letter, to the window in front."""
    _modifiers_up()
    vk = ord(key.upper())
    u32.keybd_event(0x11, 0, 0, 0)
    u32.keybd_event(vk, 0, 0, 0)
    u32.keybd_event(vk, 0, 2, 0)
    u32.keybd_event(0x11, 0, 2, 0)


def copy_selection(hwnd) -> str | None:
    """The text selected in that window: Ctrl+C, read, and the clipboard put back as it was (a picture or files on it
    are lost: the tool says so before).
    None when nothing was selected (the clipboard didn't change)."""
    if not focus(hwnd):
        raise RuntimeError("couldn't bring the window to the front")
    keep = _saved()
    before = clipboard_seq()
    ctrl("c")
    for _ in range(40):
        time.sleep(0.025)
        if clipboard_seq() != before:
            break
    else:
        return None
    time.sleep(0.05)
    text = get_clipboard()
    _restore(keep)
    return text


def paste_text(hwnd, text: str) -> None:
    """Types the text over the selection by pasting it (and puts the clipboard back)."""
    if not focus(hwnd):
        raise RuntimeError("couldn't bring the window to the front")
    keep = _saved()
    set_clipboard(text)
    ctrl("v")
    time.sleep(0.35)                                         # the program reads the clipboard when it gets the keys
    _restore(keep)


def lock() -> bool:
    return bool(u32.LockWorkStation())
