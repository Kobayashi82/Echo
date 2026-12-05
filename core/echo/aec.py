"""Echo cancellation: take out of the microphone whatever the PC is playing (her own voice, music, videos).

Same design as K-Desktop's voice (EchoCanceller / EchoReference / EchoDelay):
  * Reference: WASAPI loopback of the default output device, resampled to 16 kHz mono, placed on a clock
    (perf_counter ticks at 16 kHz) shared with the microphone.
  * Delay: how late the echo reaches the microphone, found by GCC-PHAT cross-correlation every few seconds
    while something plays (devices don't report their whole latency).
  * Canceller: SpeexDSP's adaptive filter (MDF) alone, without the call-style residual suppression, so the
    user's voice is never turned down (speech recognition needs the first syllables).
"""
from __future__ import annotations

import ctypes
import threading
import time
from pathlib import Path

import numpy as np

SR = 16000
FRAME = 160                     # 10 ms
FILTER = 4096                   # 256 ms of echo tail
DLL = Path(__file__).resolve().parents[1] / "bin" / "speexdsp.dll"


def now_tick() -> int:
    return int(time.perf_counter() * SR)


class StreamClock:
    """Places a stream's samples on the clock one after another while packets come when expected, so the jitter
    of arrival times doesn't move them; anew after a gap or a glitch (> 20 ms off)."""

    def __init__(self):
        self.next = None

    def place(self, tick: int, count: int) -> int:
        if self.next is None or abs(tick - self.next) > SR // 50:
            self.next = tick
        start = self.next
        self.next += count
        return start


class Speex:
    def __init__(self):
        d = ctypes.CDLL(str(DLL))
        d.speex_echo_state_init.restype = ctypes.c_void_p
        d.speex_echo_state_init.argtypes = [ctypes.c_int, ctypes.c_int]
        d.speex_echo_cancellation.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        d.speex_echo_state_reset.argtypes = [ctypes.c_void_p]
        d.speex_echo_ctl.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        self.d = d
        self.st = d.speex_echo_state_init(FRAME, FILTER)
        rate = ctypes.c_int(SR)
        d.speex_echo_ctl(self.st, 24, ctypes.byref(rate))  # SPEEX_ECHO_SET_SAMPLING_RATE
        self._cap = np.zeros(FRAME, np.int16); self._ref = np.zeros(FRAME, np.int16); self._out = np.zeros(FRAME, np.int16)
        # residual echo suppressor, only for deciding whether the user speaks (never for what gets transcribed)
        d.speex_preprocess_state_init.restype = ctypes.c_void_p
        d.speex_preprocess_state_init.argtypes = [ctypes.c_int, ctypes.c_int]
        d.speex_preprocess_ctl.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        d.speex_preprocess_run.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.pp = d.speex_preprocess_state_init(FRAME, SR)
        off, on, noise = ctypes.c_int(0), ctypes.c_int(1), ctypes.c_int(-12)
        sup, sup_act = ctypes.c_int(-45), ctypes.c_int(-30)
        d.speex_preprocess_ctl(self.pp, 0, ctypes.byref(on))            # DENOISE on: the echo suppression lives in it
        d.speex_preprocess_ctl(self.pp, 8, ctypes.byref(noise))         # NOISE_SUPPRESS (mild, dB)
        d.speex_preprocess_ctl(self.pp, 2, ctypes.byref(off))           # AGC off
        d.speex_preprocess_ctl(self.pp, 24, ctypes.c_void_p(self.st))   # ECHO_STATE
        d.speex_preprocess_ctl(self.pp, 20, ctypes.byref(sup))          # ECHO_SUPPRESS (dB)
        d.speex_preprocess_ctl(self.pp, 22, ctypes.byref(sup_act))      # ECHO_SUPPRESS_ACTIVE (dB)
        self._pp = np.zeros(FRAME, np.int16)

    def cancel(self, mic: np.ndarray, ref: np.ndarray) -> np.ndarray:
        self._cap[:] = np.clip(mic * 32767, -32768, 32767); self._ref[:] = np.clip(ref * 32767, -32768, 32767)
        self.d.speex_echo_cancellation(self.st, self._cap.ctypes.data, self._ref.ctypes.data, self._out.ctypes.data)
        self._pp[:] = self._out
        self.d.speex_preprocess_run(self.pp, self._pp.ctypes.data)
        self.suppressed = self._pp.astype(np.float32) / 32768
        return self._out.astype(np.float32) / 32768

    def reset(self):
        self.d.speex_echo_state_reset(self.st)


class Reference:
    """What the PC plays, 16 kHz mono, on the perf_counter clock (ring buffer of 20 s)."""

    def __init__(self, seconds: int = 20):
        self.n = SR * seconds
        self.buf = np.zeros(self.n, np.float32)
        self.last = None          # tick just after the newest sample
        self.lock = threading.Lock()
        self.running = False
        self.error = None

    def start(self):
        self.running = True
        threading.Thread(target=self._loop, daemon=True, name="loopback").start()

    def _loop(self):
        try:
            import soundcard as sc
            import soxr
            spk = sc.default_speaker()
            mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
            rs = soxr.ResampleStream(48000, SR, 1, dtype="float32")
            clock = StreamClock()
            with mic.recorder(samplerate=48000, channels=2, blocksize=480) as rec:
                while self.running:
                    x = rec.record(numframes=480)               # 10 ms
                    t_end = now_tick()
                    y = rs.resample_chunk(x.mean(axis=1).astype(np.float32))
                    if len(y):
                        self._write(clock.place(t_end - len(y), len(y)), y)
        except Exception as e:  # no loopback: echo cancellation off, the rest keeps working
            self.error = repr(e)
            self.running = False

    def _write(self, tick: int, y: np.ndarray):
        with self.lock:
            idx = np.arange(tick, tick + len(y)) % self.n
            self.buf[idx] = y
            self.last = tick + len(y)

    def read(self, tick: int, count: int) -> np.ndarray:
        with self.lock:
            if self.last is None or tick + count <= self.last - self.n or tick >= self.last:
                return np.zeros(count, np.float32)
            out = self.buf[np.arange(tick, tick + count) % self.n].copy()
            if tick + count > self.last:
                out[self.last - tick:] = 0
            return out


def gcc_phat(mic: np.ndarray, ref: np.ndarray, max_late: int, max_early: int):
    """Delay (samples) at which ref best explains mic. ref starts max_late before mic, ends max_early after."""
    if np.sqrt(np.mean(mic ** 2)) < 1e-4 or np.sqrt(np.mean(ref ** 2)) < 1e-3:
        return None
    n = 1 << int(np.ceil(np.log2(len(mic) + len(ref))))
    A = np.fft.rfft(mic, n); B = np.fft.rfft(ref, n)
    X = np.conj(A) * B
    X /= np.abs(X) + 1e-12
    cc = np.fft.irfft(X, n)
    # ref index max_late corresponds to mic index 0 at zero delay; lag d => ref[max_late - d] aligns mic[0]
    lags = np.arange(-max_early, max_late + 1)
    vals = cc[(max_late - lags) % n]
    k = int(np.argmax(vals))
    if vals[k] < 6 * (np.median(np.abs(vals)) + 1e-12):   # no single clear peak
        return None
    return int(lags[k])


class EchoProcessor:
    """mic frame (10 ms, its tick) -> cleaned frame. Learns the echo delay while something plays."""

    def __init__(self):
        self.speex = Speex()
        self.ref = Reference()
        self.ref.start()
        self.mic_clock = StreamClock()
        self.delay = SR // 10                # samples the echo comes after the clock says (refined by GCC-PHAT)
        self.hist_mic = np.zeros(SR * 3 // 2, np.float32)
        self.hist_tick = None
        self.next_check = 0
        self.ref_level = 0.0                 # recent loudness of what plays (for the listener)
        # double-talk detector: how much of the PC's sound reaches the mic (energy gain), learnt while only the PC sounds
        self.g2 = None
        self.g2_n = 0
        self.e_mic = np.zeros(30); self.e_ref = np.zeros(30); self._k = 0   # last 300 ms (room reverb lingers)
        self.system = False                  # True: Windows' own canceller already took the PC's sound out of the mic

    @property
    def active(self) -> bool:
        return self.ref.running

    def process(self, mic: np.ndarray, tick: int):
        """-> (for transcription: echo filtered, for the speech detector: also residual-suppressed)"""
        tick = self.mic_clock.place(tick, len(mic))
        if not self.ref.running:
            return mic, mic
        # wait briefly for the reference of this moment to arrive
        need = tick - self.delay + FRAME
        for _ in range(5):
            if self.ref.last is not None and self.ref.last >= need:
                break
            time.sleep(0.004)
        r = self.ref.read(tick - self.delay, FRAME)
        self.ref_level = 0.9 * self.ref_level + 0.1 * float(np.sqrt(np.mean(r ** 2)))
        if self.system:
            return mic, mic
        self.e_mic[self._k] = float(np.mean(mic ** 2)); self.e_ref[self._k] = float(np.mean(r ** 2))
        self._k = (self._k + 1) % len(self.e_mic)
        # history for the delay check
        self.hist_mic = np.roll(self.hist_mic, -FRAME); self.hist_mic[-FRAME:] = mic
        self.hist_tick = tick + FRAME - len(self.hist_mic)
        if tick >= self.next_check:
            self.next_check = tick + SR * 2
            self._check_delay()
        clean = self.speex.cancel(mic, r)
        return clean, self.speex.suppressed

    def _recent(self, arr) -> float:
        idx = [(self._k - 1 - i) % len(arr) for i in range(10)]   # last 100 ms
        return float(arr[idx].mean())

    def _recent_mic(self) -> float:
        return self._recent(self.e_mic)

    def _ref_energy(self) -> float:
        # the larger of: the last 100 ms (onsets) and the last 300 ms (the room's reverb tail after a word)
        return max(self._recent(self.e_ref), float(self.e_ref.mean()))

    def learn_gain(self):
        """Called while nobody speaks: update how loud the PC's sound arrives at the mic."""
        er = self._ref_energy()
        if er < 1e-7:
            return
        g = self._recent_mic() / er
        self.g2_n += 1
        a = 0.3 if self.g2_n < 30 else 0.05          # learn fast at first, then slowly
        self.g2 = g if self.g2 is None else (1 - a) * self.g2 + a * g

    def talk_ratio(self) -> float:
        """Mic energy over the echo expected from what plays (last 100 ms). ~1 = only echo; >> 1 = someone talks."""
        er = self._ref_energy()
        if self.system or er < 1e-7 or self.g2 is None:
            return float("inf")
        return float(self._recent_mic() / (self.g2 * er + 1e-9))

    def _check_delay(self):
        late, early = SR * 2 // 5, SR // 20
        t0 = self.hist_tick
        ref = self.ref.read(t0 - late, len(self.hist_mic) + late + early)
        d = gcc_phat(self.hist_mic, ref, late, early)
        if d is not None and abs(d - self.delay) > SR // 100:   # moved > 10 ms: the filter has to relearn
            self.delay = d
            self.speex.reset()
