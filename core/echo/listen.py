"""Microphone + Silero VAD. Runs in its own thread and reports to the asyncio loop:
  on_start()               speech began
  on_energy(level 0..1)    while speaking (~15 per second)
  on_end(pcm16k float32)   speech ended (segment with a little pre-roll)
  peek() -> pcm so far     the current segment, for early checks (barge-in)
"""
from __future__ import annotations

import collections
import queue
import threading
import time

import numpy as np

SR = 16000
CHUNK = 512  # 32 ms, what Silero expects at 16 kHz
FRAME = 160  # 10 ms, what the echo canceller works on


def _sd_index(endpoint_id):
    """sounddevice's index of a Windows endpoint (by name), for the fallback capture; None = default."""
    if not endpoint_id:
        return None
    try:
        import sounddevice as sd
        from .wincapture import capture_devices
        name = next((d["name"] for d in capture_devices() if d["id"] == endpoint_id), None)
        for i, d in enumerate(sd.query_devices()):
            if name and d["max_input_channels"] > 0 and d["hostapi"] == sd.default.hostapi and d["name"] in name:
                return i
    except Exception:
        pass
    return None


class Listener:
    def __init__(self, cfg: dict, on_start, on_energy, on_end, echo=None):
        self.cfg = cfg
        self.on_start, self.on_energy, self.on_end = on_start, on_energy, on_end
        self.q: queue.Queue = queue.Queue()
        self.echo = echo            # EchoProcessor or None
        self.stream = None
        self.running = False
        self.muted = False
        self._seg: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._person = [0, 0]   # voiced chunks, of which louder than the echo

    def start(self):
        import sounddevice as sd
        from silero_vad import load_silero_vad

        self.model = load_silero_vad(onnx=True)
        self.running = True
        self.system_aec = False
        self.wincap = None
        device = self.cfg.get("device")
        if self.cfg.get("capture", "windows") == "windows":
            # Windows' own echo canceller (Voice Clarity / the driver's): removes everything the PC plays
            from .wincapture import WinCapture
            wc = WinCapture(lambda f, tick: self.q.put((f, tick)), FRAME, device if isinstance(device, str) else None)
            if wc.start() and wc.aec_on:
                self.wincap, self.system_aec = wc, True
            else:
                wc.stop()
                import logging
                logging.getLogger("echo").warning("listener: Windows offers no echo cancellation for this mic (%s): using Echo's own",
                                                  wc.error or "off")
        if self.echo is not None:
            self.echo.system = self.system_aec
        if not self.system_aec:
            index = device if isinstance(device, int) else _sd_index(device)
            self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=FRAME,
                                         device=index, callback=self._cb, latency="low")
            self.stream.start()
        threading.Thread(target=self._loop, daemon=True, name="vad").start()

    def stop(self):
        self.running = False
        if self.wincap:
            self.wincap.stop(); self.wincap = None
        if self.stream:
            self.stream.stop(); self.stream.close(); self.stream = None

    def _cb(self, indata, frames, t, status):
        from .aec import now_tick
        self.q.put((indata[:, 0].copy(), now_tick() - frames))

    def peek(self) -> np.ndarray:
        with self._lock:
            return np.concatenate(self._seg) if self._seg else np.zeros(0, np.float32)

    def person_fraction(self) -> float:
        """Share of the current segment's voiced chunks louder than the PC's echo explains (1 when nothing plays)."""
        return self._person[1] / self._person[0] if self._person[0] else 1.0

    def peek_ref(self, n: int):
        """What the PC played over the last n samples (+-0.5 s), or None without echo reference."""
        if self.echo is None or not self.echo.active:
            return None
        from .aec import now_tick
        return self.echo.ref.read(now_tick() - n - self.echo.delay - SR // 2, n + SR)

    def _loop(self):
        import torch

        pre = collections.deque(maxlen=10)  # ~320 ms pre-roll
        speaking, silence_ms, speech_ms, last_energy, run = False, 0.0, 0.0, 0.0, 0
        seg_clean = seg_det = 0.0; seg_play = seg_voiced = seg_person = 0
        acc = np.zeros(0, np.float32); accd = np.zeros(0, np.float32)
        while self.running:
            try:
                frame, tick = self.q.get(timeout=0.2)
            except queue.Empty:
                continue
            det = frame
            if self.echo is not None:
                frame, det = self.echo.process(frame, tick)
            acc = np.concatenate([acc, frame]); accd = np.concatenate([accd, det])
            if len(acc) < CHUNK:
                continue
            x, acc = acc[:CHUNK], acc[CHUNK:]
            xd, accd = accd[:CHUNK], accd[CHUNK:]
            if self.muted or not self.cfg.get("enabled", True):
                if speaking:
                    speaking = False
                    with self._lock:
                        self._seg = []
                pre.clear()
                continue
            p = float(self.model(torch.from_numpy(xd), SR).item())   # decide on the echo-suppressed signal
            playing = self.echo is not None and self.echo.ref_level > 0.003
            thr = self.cfg.get("vad_threshold", 0.5)
            if playing and not self.system_aec:   # something sounds and only our canceller: be surer it is a person
                thr = min(0.9, thr + 0.25)
            e_clean, e_det = float(np.mean(x ** 2)), float(np.mean(xd ** 2))
            dt_thr = self.cfg.get("double_talk", 3.0)
            ratio = self.echo.talk_ratio() if playing else float("inf")
            person = ratio >= dt_thr                 # louder than the PC's own echo can explain
            if playing and not speaking and p < 0.3:
                self.echo.learn_gain()
            self.person_now = person
            if not speaking:
                pre.append(x)
                # in open mode only voices louder than the PC's echo start a segment; with her name required,
                # everything is transcribed and the words decide (the energy gate missed people talking over videos)
                gate = person or self.cfg.get("mode", "hybrid") != "open"
                run = run + 1 if p >= thr and gate else 0
                if run >= 3:                 # ~100 ms of speech, not a single blip
                    speaking, silence_ms, speech_ms, run = True, 0.0, 96.0, 0
                    seg_clean, seg_det, seg_play, seg_voiced, seg_person = 0.0, 0.0, 0, 0, 0
                    self._person = [0, 0]
                    with self._lock:
                        self._seg = list(pre)
                    self.on_start()
            else:
                with self._lock:
                    self._seg.append(x)
                speech_ms += 32
                if p >= thr - 0.15:
                    seg_clean += e_clean; seg_det += e_det
                    seg_voiced += 1; seg_person += person
                    self._person = [seg_voiced, seg_person]
                seg_play += playing
                silence_ms = silence_ms + 32 if p < thr - 0.15 else 0.0
                now = time.monotonic()
                if now - last_energy > 0.066:
                    last_energy = now
                    self.on_energy(min(1.0, float(np.sqrt(np.mean(x ** 2))) * 12))
                if silence_ms >= self.cfg.get("min_silence_ms", 600):
                    speaking = False
                    seg = self.peek()
                    with self._lock:
                        self._seg = []
                    self.model.reset_states()
                    voiced = speech_ms - silence_ms
                    # a person survives the echo suppressor; the PC's own sound mostly doesn't
                    kept = float(np.sqrt(seg_det / seg_clean)) if seg_clean > 0 else 1.0
                    info = {"kept": round(kept, 3), "playing": seg_play > 0, "ms": int(voiced),
                            "person": round(seg_person / max(1, seg_voiced), 2)}
                    if info["playing"] and self.echo is not None:
                        # what the PC played over the same stretch (+-0.5 s), to compare words with
                        from .aec import now_tick
                        n = len(seg)
                        info["ref"] = self.echo.ref.read(now_tick() - n - self.echo.delay - SR // 2, n + SR)
                    self.on_end(seg if voiced >= self.cfg.get("min_speech_ms", 250) else None, info)
