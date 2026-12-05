"""The microphone through Windows' own echo canceller (Voice Clarity or the driver's), the one Teams and Discord use.

Opening the mic in the Communications category makes Windows remove from it everything that sounds on the chosen
output: Echo's voice, a video, a game, whatever the program. The reference is mixed inside the audio engine (all
programs, all channels, sample-accurate), which an app-side canceller with its own loopback can't match: that is why
stereo films leaked through Speex.

Interfaces and IDs from the Windows SDK (um/audioclient.h, um/mmdeviceapi.h, shared/ksmedia.h, 10.0.26100).
Windows 11 22H2+ for choosing the echo reference; Voice Clarity ships with Windows 11 24H2+ for devices whose driver
has no echo canceller of its own. `aec_on` says whether Windows actually turned it on for this stream.
"""
from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import HRESULT, POINTER, byref, c_float, c_int16, c_uint64, c_void_p, cast
from ctypes.wintypes import BOOL, DWORD, LPCWSTR, LPWSTR, UINT, WORD

import numpy as np
from comtypes import COMMETHOD, GUID, IUnknown, CoCreateInstance, CLSCTX_ALL

LOG = logging.getLogger("echo")
REFERENCE_TIME = ctypes.c_longlong


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [("wFormatTag", WORD), ("nChannels", WORD), ("nSamplesPerSec", DWORD), ("nAvgBytesPerSec", DWORD),
                ("nBlockAlign", WORD), ("wBitsPerSample", WORD), ("cbSize", WORD)]


class WAVEFORMATEXTENSIBLE(ctypes.Structure):
    _fields_ = [("Format", WAVEFORMATEX), ("wValidBitsPerSample", WORD), ("dwChannelMask", DWORD), ("SubFormat", GUID)]


class AudioClientProperties(ctypes.Structure):
    _fields_ = [("cbSize", UINT), ("bIsOffload", BOOL), ("eCategory", ctypes.c_int), ("Options", ctypes.c_int)]


class AUDIO_EFFECT(ctypes.Structure):
    _fields_ = [("id", GUID), ("canSetState", BOOL), ("state", ctypes.c_int)]


class IMMDevice(IUnknown):
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], DWORD, "ctx"),
                  (["in"], c_void_p, "params"), (["out"], POINTER(POINTER(IUnknown)), "out")),
        COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], DWORD, "access"), (["out"], POINTER(c_void_p), "store")),
        COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(LPWSTR), "id")),
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(DWORD), "state")),
    ]


class IMMDeviceCollection(IUnknown):
    _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(UINT), "n")),
        COMMETHOD([], HRESULT, "Item", (["in"], UINT, "i"), (["out"], POINTER(POINTER(IMMDevice)), "dev")),
    ]


class IMMDeviceEnumerator(IUnknown):
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], ctypes.c_int, "flow"), (["in"], DWORD, "mask"),
                  (["out"], POINTER(POINTER(IMMDeviceCollection)), "devs")),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], ctypes.c_int, "flow"), (["in"], ctypes.c_int, "role"),
                  (["out"], POINTER(POINTER(IMMDevice)), "dev")),
        COMMETHOD([], HRESULT, "GetDevice", (["in"], LPCWSTR, "id"), (["out"], POINTER(POINTER(IMMDevice)), "dev")),
    ]


CLSID_MMDeviceEnumerator = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")


class IAudioClient(IUnknown):
    _iid_ = GUID("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Initialize", (["in"], ctypes.c_int, "mode"), (["in"], DWORD, "flags"),
                  (["in"], REFERENCE_TIME, "buffer"), (["in"], REFERENCE_TIME, "period"),
                  (["in"], POINTER(WAVEFORMATEX), "fmt"), (["in"], POINTER(GUID), "session")),
        COMMETHOD([], HRESULT, "GetBufferSize", (["out"], POINTER(UINT), "frames")),
        COMMETHOD([], HRESULT, "GetStreamLatency", (["out"], POINTER(REFERENCE_TIME), "latency")),
        COMMETHOD([], HRESULT, "GetCurrentPadding", (["out"], POINTER(UINT), "padding")),
        COMMETHOD([], HRESULT, "IsFormatSupported", (["in"], ctypes.c_int, "mode"), (["in"], POINTER(WAVEFORMATEX), "fmt"),
                  (["out"], POINTER(POINTER(WAVEFORMATEX)), "closest")),
        COMMETHOD([], HRESULT, "GetMixFormat", (["out"], POINTER(POINTER(WAVEFORMATEX)), "fmt")),
        COMMETHOD([], HRESULT, "GetDevicePeriod", (["out"], POINTER(REFERENCE_TIME), "default"), (["out"], POINTER(REFERENCE_TIME), "minimum")),
        COMMETHOD([], HRESULT, "Start"),
        COMMETHOD([], HRESULT, "Stop"),
        COMMETHOD([], HRESULT, "Reset"),
        COMMETHOD([], HRESULT, "SetEventHandle", (["in"], c_void_p, "event")),
        COMMETHOD([], HRESULT, "GetService", (["in"], POINTER(GUID), "iid"), (["out"], POINTER(POINTER(IUnknown)), "svc")),
    ]


class IAudioClient2(IAudioClient):
    _iid_ = GUID("{726778CD-F60A-4eda-82DE-E47610CD78AA}")
    _methods_ = [
        COMMETHOD([], HRESULT, "IsOffloadCapable", (["in"], ctypes.c_int, "category"), (["out"], POINTER(BOOL), "capable")),
        COMMETHOD([], HRESULT, "SetClientProperties", (["in"], POINTER(AudioClientProperties), "props")),
        COMMETHOD([], HRESULT, "GetBufferSizeLimits", (["in"], POINTER(WAVEFORMATEX), "fmt"), (["in"], BOOL, "event"),
                  (["out"], POINTER(REFERENCE_TIME), "min"), (["out"], POINTER(REFERENCE_TIME), "max")),
    ]


class IAudioCaptureClient(IUnknown):
    _iid_ = GUID("{C8ADBD64-E71E-48a0-A4DE-185C395CD317}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetBuffer", (["out"], POINTER(c_void_p), "data"), (["out"], POINTER(UINT), "frames"),
                  (["out"], POINTER(DWORD), "flags"), (["out"], POINTER(c_uint64), "devpos"), (["out"], POINTER(c_uint64), "qpcpos")),
        COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], UINT, "frames")),
        COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], POINTER(UINT), "frames")),
    ]


class IAudioEffectsManager(IUnknown):
    _iid_ = GUID("{4460B3AE-4B44-4527-8676-7548A8ACD260}")
    _methods_ = [
        COMMETHOD([], HRESULT, "RegisterAudioEffectsChangedNotificationCallback", (["in"], c_void_p, "cb")),
        COMMETHOD([], HRESULT, "UnregisterAudioEffectsChangedNotificationCallback", (["in"], c_void_p, "cb")),
        COMMETHOD([], HRESULT, "GetAudioEffects", (["out"], POINTER(POINTER(AUDIO_EFFECT)), "effects"), (["out"], POINTER(UINT), "n")),
        COMMETHOD([], HRESULT, "SetAudioEffectState", (["in"], GUID, "id"), (["in"], ctypes.c_int, "state")),
    ]


class IAcousticEchoCancellationControl(IUnknown):
    _iid_ = GUID("{f4ae25b5-aaa3-437d-b6b3-dbbe2d0e9549}")
    _methods_ = [COMMETHOD([], HRESULT, "SetEchoCancellationRenderEndpoint", (["in"], LPCWSTR, "endpoint"))]


class IAudioClientDuckingControl(IUnknown):
    _iid_ = GUID("{C789D381-A28C-4168-B28F-D3A837924DC3}")
    _methods_ = [COMMETHOD([], HRESULT, "SetDuckingOptionsForCurrentStream", (["in"], ctypes.c_int, "options"))]


AEC_EFFECT = GUID("{6f64adbe-8211-11e2-8c70-2c27d7f001fa}")      # AUDIO_EFFECT_TYPE_ACOUSTIC_ECHO_CANCELLATION
NS_EFFECT = GUID("{6f64adbf-8211-11e2-8c70-2c27d7f001fa}")       # ..._NOISE_SUPPRESSION
FLOAT_SUBTYPE = GUID("{00000003-0000-0010-8000-00aa00389b71}")
E_CAPTURE, E_RENDER, ROLE_CONSOLE, ROLE_COMMUNICATIONS = 1, 0, 0, 2
CATEGORY_COMMUNICATIONS = 3
DO_NOT_DUCK_OTHER_STREAMS = 1
AUDCLNT_BUFFERFLAGS_SILENT = 0x2
_ole32 = ctypes.windll.ole32


def _enumerator() -> IMMDeviceEnumerator:
    return CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, CLSCTX_ALL)


def capture_devices() -> list[dict]:
    """Active microphones: {id, name}."""
    from pycaw.pycaw import AudioUtilities
    out = []
    for d in AudioUtilities.GetAllDevices():
        try:
            if d.state.value == 1 and d.id and "{0.0.1." in d.id:    # active capture endpoints
                out.append({"id": d.id, "name": d.FriendlyName})
        except Exception:
            pass
    return out


class WinCapture:
    """16 kHz mono float frames of `frame` samples to on_frame(frame, qpc_tick), from Windows' echo-cancelled mic."""

    def __init__(self, on_frame, frame: int = 160, device_id: str | None = None, render_id: str | None = None):
        self.on_frame, self.frame = on_frame, frame
        self.device_id, self.render_id = device_id, render_id
        self.aec_on: bool | None = None
        self.effects: list[str] = []
        self.error: str | None = None
        self.running = False
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, timeout: float = 5.0) -> bool:
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="wincapture")
        self._thread.start()
        self._ready.wait(timeout)
        return self.error is None and self.running

    def stop(self):
        self.running = False
        if self._thread:
            self._thread.join(2)

    # ---------- capture thread ----------
    def _run(self):
        import comtypes
        import soxr
        comtypes.CoInitialize()
        try:
            en = _enumerator()
            dev = en.GetDevice(self.device_id) if self.device_id else en.GetDefaultAudioEndpoint(E_CAPTURE, ROLE_CONSOLE)
            client = dev.Activate(byref(IAudioClient2._iid_), CLSCTX_ALL, None).QueryInterface(IAudioClient2)
            props = AudioClientProperties(ctypes.sizeof(AudioClientProperties), False, CATEGORY_COMMUNICATIONS, 0)
            client.SetClientProperties(byref(props))
            pfmt = client.GetMixFormat()
            fmt = pfmt.contents
            channels, rate, bits = fmt.nChannels, fmt.nSamplesPerSec, fmt.wBitsPerSample
            is_float = fmt.wFormatTag == 3 or (fmt.wFormatTag == 0xFFFE and
                                               cast(pfmt, POINTER(WAVEFORMATEXTENSIBLE)).contents.SubFormat == FLOAT_SUBTYPE)
            client.Initialize(0, 0, 2_000_000, 0, pfmt, None)        # shared, 200 ms buffer, polled
            cap = client.GetService(byref(IAudioCaptureClient._iid_)).QueryInterface(IAudioCaptureClient)
            try:
                ducking = client.GetService(byref(IAudioClientDuckingControl._iid_)).QueryInterface(IAudioClientDuckingControl)
                ducking.SetDuckingOptionsForCurrentStream(DO_NOT_DUCK_OTHER_STREAMS)   # Echo ducks by itself, gently
            except Exception:
                pass
            try:
                aec = client.GetService(byref(IAcousticEchoCancellationControl._iid_)).QueryInterface(IAcousticEchoCancellationControl)
                render = self.render_id or en.GetDefaultAudioEndpoint(E_RENDER, ROLE_CONSOLE).GetId()
                aec.SetEchoCancellationRenderEndpoint(render)
            except Exception as e:
                LOG.info("wincapture: echo reference not selectable (%s): Windows uses the default output", e)
            self._read_effects(client)
            resampler = soxr.ResampleStream(rate, 16000, 1, dtype="float32", quality="HQ")
            client.Start()
            LOG.info("wincapture: %d Hz %d ch %s, echo cancellation %s, effects %s", rate, channels,
                     "float" if is_float else f"int{bits}", "ON" if self.aec_on else "OFF", self.effects)
            self._ready.set()
            pending = np.zeros(0, np.float32)
            freq = ctypes.c_int64()
            ctypes.windll.kernel32.QueryPerformanceFrequency(byref(freq))
            while self.running:
                n = cap.GetNextPacketSize()
                if n == 0:
                    time.sleep(0.005)
                    continue
                data, frames, flags, _, qpc = cap.GetBuffer()
                if flags & AUDCLNT_BUFFERFLAGS_SILENT or not data:
                    x = np.zeros((frames, channels), np.float32)
                elif is_float:
                    x = np.ctypeslib.as_array(cast(data, POINTER(c_float)), (frames * channels,)).reshape(frames, channels).copy()
                else:
                    x = np.ctypeslib.as_array(cast(data, POINTER(c_int16)), (frames * channels,)).reshape(frames, channels).astype(np.float32) / 32768
                cap.ReleaseBuffer(frames)
                y = resampler.resample_chunk(x.mean(axis=1).astype(np.float32))
                if len(y) == 0:
                    continue
                # qpc of the packet's first sample (100 ns units) -> 16 kHz ticks, back-dated by what is still pending
                tick = int(qpc * 1e-7 * 16000) - len(pending)
                pending = np.concatenate([pending, y])
                while len(pending) >= self.frame:
                    self.on_frame(pending[:self.frame], tick)
                    pending, tick = pending[self.frame:], tick + self.frame
            client.Stop()
        except Exception as e:
            self.error = str(e)
            LOG.warning("wincapture: unavailable: %s", e)
            self.running = False
            self._ready.set()

    def _read_effects(self, client):
        try:
            mgr = client.GetService(byref(IAudioEffectsManager._iid_)).QueryInterface(IAudioEffectsManager)
            arr, n = mgr.GetAudioEffects()
            names = {str(AEC_EFFECT): "echo cancellation", str(NS_EFFECT): "noise suppression"}
            self.aec_on = False
            for i in range(n):
                e = arr[i]
                name = names.get(str(e.id), str(e.id))
                self.effects.append(f"{name}:{'on' if e.state else 'off'}")
                if str(e.id) == str(AEC_EFFECT) and e.state:
                    self.aec_on = True
            _ole32.CoTaskMemFree(arr)
        except Exception as e:
            LOG.info("wincapture: effects not readable (%s)", e)


if __name__ == "__main__":
    # Probe: record N seconds through Windows' canceller and, at the same time, the raw mic (sounddevice); compare.
    import sys
    import sounddevice as sd
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 8
    comm, raw = [], []
    w = WinCapture(lambda f, t: comm.append(f.copy()))
    ok = w.start()
    print("started:", ok, "aec_on:", w.aec_on, "effects:", w.effects, "error:", w.error)
    with sd.InputStream(samplerate=16000, channels=1, dtype="float32", callback=lambda d, *a: raw.append(d[:, 0].copy())):
        time.sleep(secs)
    w.stop()
    c, r = np.concatenate(comm) if comm else np.zeros(1), np.concatenate(raw)
    rms = lambda y: float(np.sqrt(np.mean(y ** 2)) + 1e-9)
    print(f"raw mic rms {rms(r):.4f}  windows-aec rms {rms(c):.4f}  ({20 * np.log10(rms(r) / rms(c)):.1f} dB less)")
    import soundfile as sf
    from pathlib import Path
    out = Path(__file__).resolve().parents[2] / "logs" / "wincapture"
    out.mkdir(parents=True, exist_ok=True)
    sf.write(out / "raw.wav", r, 16000); sf.write(out / "aec.wav", c, 16000)
    try:
        import onnx_asr
        asr = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", str(Path(__file__).resolve().parents[2] / "models" / "parakeet-v3"), quantization="int8")
        print("raw heard:", asr.recognize(r[:16000 * 20], sample_rate=16000))
        print("aec heard:", asr.recognize(c[:16000 * 20], sample_rate=16000))
    except Exception as e:
        print("asr:", e)
