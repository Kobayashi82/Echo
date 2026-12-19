"""K-Lab's voice service: Libra (she speaks) and Parakeet (she hears), one copy for every program on the PC.

It is reached through K-Lab (port 8082, OpenAI's audio API); K-Lab starts it with the first request. If K-Lab itself is
closed it is started here. Plain blocking calls: they are made from the TTS and CPU threads, never from the event loop.
"""
from __future__ import annotations

import http.client
import io
import json
import logging
import subprocess
import threading
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

import numpy as np

from .config import KLAB

LOG = logging.getLogger("echo")
URL = "http://127.0.0.1:8082"
EXE = KLAB / "K-Lab" / "bin" / "K-Lab.exe"


class VoiceService:
    def __init__(self, url: str = URL):
        self.host = urlsplit(url).netloc
        self._local = threading.local()         # one connection per thread, kept open: a request costs ~1 ms
        self._starting = threading.Lock()

    # ---------- requests ----------
    def _send(self, method: str, path: str, body: bytes | None, kind: str, timeout: float) -> tuple[int, bytes]:
        for again in (True, False):
            con = getattr(self._local, "con", None)
            fresh = con is None
            if fresh:
                con = self._local.con = http.client.HTTPConnection(self.host, timeout=timeout)
            try:
                con.timeout = timeout
                if con.sock is not None:
                    con.sock.settimeout(timeout)
                con.request(method, path, body, {"Content-Type": kind} if body is not None else {})
                r = con.getresponse()
                return r.status, r.read()
            except (OSError, http.client.HTTPException) as e:
                con.close()
                self._local.con = None
                # a kept connection that the other side had closed: once more, on a new one
                if fresh or not again or isinstance(e, TimeoutError):
                    raise
        raise ConnectionError("unreachable")

    def _ask(self, method: str, path: str, body: bytes | None = None, kind: str = "application/json", timeout: float = 120) -> bytes:
        try:
            code, data = self._send(method, path, body, kind, timeout)
        except ConnectionRefusedError:
            self._start_klab()
            code, data = self._send(method, path, body, kind, timeout)
        if code != 200:
            try:
                why = json.loads(data)["error"]["message"]
            except (ValueError, KeyError, TypeError):
                why = data[:200].decode("utf-8", "replace")
            raise RuntimeError(f"voice service: {why} ({code})")
        return data

    def _start_klab(self):
        """K-Lab starts with Windows; closed, she could neither hear nor talk."""
        with self._starting:
            try:
                self._send("GET", "/health", None, "", 5)
                return                          # another thread has just started it
            except OSError:
                pass
            if not EXE.exists():
                raise ConnectionError(f"K-Lab is closed and {EXE} is not there")
            LOG.info("voice: K-Lab is closed: starting it")
            subprocess.Popen([str(EXE), "--oculto"], cwd=str(EXE.parent))
            end = time.monotonic() + 30
            while True:
                try:
                    self._send("GET", "/health", None, "", 5)
                    return
                except OSError:
                    if time.monotonic() > end:
                        raise
                    time.sleep(0.3)

    # ---------- what it does ----------
    def load(self, model: str):
        """«libra» onto the GPU or «parakeet» into memory (at once if it is there already)."""
        self._ask("POST", "/v1/audio/load", json.dumps({"model": model}).encode())

    def speak(self, text: str, voice: str, lang: str, style: str | None = None, pace: str | None = None, seed: int = 0) -> np.ndarray:
        body = {"input": text, "voice": voice, "lang": lang, "style": style, "pace": pace, "seed": seed, "response_format": "pcm"}
        data = self._ask("POST", "/v1/audio/speech", json.dumps(body).encode())
        return np.frombuffer(data, "<i2").astype(np.float32) / 32767

    def hear(self, pcm: np.ndarray, sample_rate: int, words: bool = False) -> dict:
        import soundfile as sf
        wav = io.BytesIO()
        sf.write(wav, np.clip(pcm, -1, 1), sample_rate, format="WAV", subtype="PCM_16")
        cut = b"--echo-voice"
        field = b'\r\nContent-Disposition: form-data; name="%s"%s\r\n\r\n%s\r\n'
        body = (cut + field % (b"file", b'; filename="a.wav"', wav.getvalue())
                + cut + field % (b"response_format", b"", b"verbose_json" if words else b"json") + cut + b"--\r\n")
        return json.loads(self._ask("POST", "/v1/audio/transcriptions", body, "multipart/form-data; boundary=echo-voice"))


class Parakeet:
    """The recognizer with the interface of onnx_asr that the rest of Echo uses."""

    def __init__(self, service: VoiceService, words: bool = False):
        self.service, self.words = service, words

    def with_timestamps(self) -> "Parakeet":
        return Parakeet(self.service, True)

    def recognize(self, pcm: np.ndarray, sample_rate: int = 16000):
        r = self.service.hear(pcm, sample_rate, self.words)
        if not self.words:
            return r["text"]
        return SimpleNamespace(text=r["text"], tokens=[" " + w["word"] for w in r["words"]], timestamps=[w["start"] for w in r["words"]])
