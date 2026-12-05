"""Turns the other programs down while she listens and talks (as K-Desktop's assistant did), and back up after.

With a film or a video lower, your sentence ends when YOU stop (not when the video pauses), Parakeet hears you better
and she is easier to hear. Per program (Windows audio sessions), never Echo itself.

Crash-safe: the volumes found are written to data/ducked.json before touching anything; if Echo dies while they are
down, the next start puts them back.
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import store
from .config import ROOT

LOG = logging.getLogger("echo")
STATE = "ducked.json"
OWN = str(ROOT).lower()        # Echo's own processes (Electron in app/, python in core/.venv)


class Ducker:
    def __init__(self):
        # COM wants every call on the thread that initialised it: one worker thread for all of them
        self._com = ThreadPoolExecutor(1, thread_name_prefix="duck", initializer=self._init_com)
        self._lock = threading.Lock()
        self.down = False
        self._saved: dict[str, float] = {}       # session key -> volume before ducking
        self._com.submit(self._recover).result()

    @staticmethod
    def _init_com():
        import comtypes
        comtypes.CoInitialize()

    @staticmethod
    def _sessions():
        from pycaw.pycaw import AudioUtilities
        out = []
        for s in AudioUtilities.GetAllSessions():
            p = s.Process
            if p is None:                     # system sounds
                continue
            try:
                exe = p.exe()
            except Exception:
                continue
            if exe.lower().startswith(OWN) or p.pid == __import__("os").getpid():
                continue
            out.append((f"{p.pid}:{exe}", exe, s.SimpleAudioVolume))
        return out

    def _recover(self):
        saved = store.read_json(STATE, {})
        if not saved:
            return
        restored = 0
        for key, exe, vol in self._sessions():
            if key in saved:
                vol.SetMasterVolume(float(saved[key]), None)
                restored += 1
        store.write_json(STATE, {})
        LOG.info("duck: volumes left down by a previous run put back (%d programs)", restored)

    # ---------- public ----------
    def duck(self, level: float):
        """Others down to `level` (0..1) of what they had. Idempotent."""
        with self._lock:
            if self.down:
                return
            self.down = True
        self._com.submit(self._duck, level)

    def restore(self):
        with self._lock:
            if not self.down:
                return
            self.down = False
        self._com.submit(self._restore)

    def close(self):
        self.restore()
        self._com.shutdown(wait=True)

    # ---------- on the COM thread ----------
    def _duck(self, level: float):
        try:
            sessions = self._sessions()
            self._saved = {key: vol.GetMasterVolume() for key, _, vol in sessions}
            store.write_json(STATE, self._saved)          # before touching anything
            self._fade(sessions, lambda key: self._saved[key] * level)
            LOG.info("duck: %d programs down to %d%%", len(sessions), round(level * 100))
        except Exception as e:
            LOG.warning("duck: could not turn programs down: %s", e)

    def _restore(self):
        try:
            sessions = [s for s in self._sessions() if s[0] in self._saved]
            self._fade(sessions, lambda key: self._saved[key])
            store.write_json(STATE, {})
            self._saved = {}
        except Exception as e:
            LOG.warning("duck: could not restore volumes: %s", e)

    @staticmethod
    def _fade(sessions, target, steps: int = 6, step_s: float = 0.03):
        start = {key: vol.GetMasterVolume() for key, _, vol in sessions}
        for i in range(1, steps + 1):
            k = i / steps
            for key, _, vol in sessions:
                try:
                    vol.SetMasterVolume(max(0.0, min(1.0, start[key] + (target(key) - start[key]) * k)), None)
                except Exception:
                    pass                       # the program closed meanwhile
            time.sleep(step_s)
