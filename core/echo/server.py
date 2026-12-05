"""Echo core: listens, thinks, speaks. WebSocket on 127.0.0.1:8770 (see docs/protocol.md).

  mic -> echo cancellation -> VAD -> Parakeet -> LLM (streaming) -> sentences -> Libra + effect -> app
"""
from __future__ import annotations

import asyncio
import base64
import difflib
import json
import logging
import re
import subprocess
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
import websockets

from . import config as cfgmod

HOST, PORT = "127.0.0.1", 8770
LOG = logging.getLogger("echo")
TAGS = ["neutral", "happy", "excited", "sad", "angry", "surprised", "thinking", "doubtful", "teasing", "tender"]
TAG_RE = re.compile(r"\[(\w+)\]")
END_RE = re.compile(r"([.!?…]+[\"')\]]*)(\s+|$)")
SOFT_RE = re.compile(r"([,;:—])\s+")


# fixed phrases, no AI: they only stop her
STOP_WORDS = {"stop", "para", "parate", "calla", "callate", "silencio", "basta", "ya", "vale ya", "shut up", "quiet",
              "enough", "cancel", "cancela", "be quiet", "stop it", "stop talking", "para ya", "dejalo", "nothing", "nada"}


def is_stop(text: str) -> bool:
    w = " ".join(re.findall(r"\w+", "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))))
    return w in STOP_WORDS


GREETINGS = {"hey", "oye", "ok", "okay", "hola", "hi", "hello", "eh", "ey", "oi", "vale", "so"}


def sound_key(word: str) -> str:
    """Rough spelling-independent key, so Parakeet's «Echo», «Eco» or «Ekko» all match the name."""
    w = "".join(c for c in unicodedata.normalize("NFD", word.lower()) if c.isalpha() and not unicodedata.combining(c))
    w = re.sub(r"(.)\1+", r"\1", w)
    w = w.replace("ch", "k").replace("qu", "k").replace("ck", "k")
    w = re.sub(r"c(?=[aou]|$)", "k", w).replace("q", "k").replace("h", "").replace("y", "i").replace("v", "b").replace("z", "s")
    return re.sub(r"(.)\1+", r"\1", w)


def called(text: str, name: str) -> tuple[bool, str]:
    """Whether the text starts by calling her (her name, maybe after «hey»/«oye»), and what comes after it."""
    want = [sound_key(w) for w in re.findall(r"\w+", name)]
    words = list(re.finditer(r"\w+", text))
    i = 0
    while i < len(words) and i < 2 and words[i].group().lower() in GREETINGS:
        i += 1
    keys = [sound_key(m.group()) for m in words[i:i + len(want)]]
    if want and keys == want:
        end = words[i + len(want) - 1].end()
        return True, text[end:].lstrip(" ,.!?¡¿;:-").strip()
    # «¿qué hora es, Echo?»: her name last, after a comma
    tail = words[-len(want):] if want and len(words) > len(want) else []
    if tail and [sound_key(m.group()) for m in tail] == want and "," in text[words[-len(want) - 1].end():tail[0].start()]:
        return True, text[:tail[0].start()].rstrip(" ,").strip() + text[tail[-1].end():].strip()
    return False, text


def clean_text(t: str) -> str:
    t = re.sub(r"[*_#`~>|]", "", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


class Core:
    def __init__(self):
        self.cfg = cfgmod.load()
        self.clients: set = set()
        self.state = "loading"
        self.history: list[dict] = []
        self.tts_pool = ThreadPoolExecutor(1, thread_name_prefix="tts")   # Libra (CUDA graphs) on one thread
        self.cpu_pool = ThreadPoolExecutor(2, thread_name_prefix="cpu")
        self.voice = None
        self.listener = None
        self.echo = None
        self.turn = None            # running response task
        self.turn_id = 0
        self.utt_seq = 0
        self.pending: set[int] = set()     # utterances sent and not finished playing
        self.unplayed: dict[int, dict] = {}  # those messages, to send again to a new window (changing mode rebuilds it)
        self.started: set[int] = set()     # utterances that already started playing once
        self.spoken: list[str] = []        # sentences of the current reply that started playing
        self.current_text = ""             # what she is saying now (for the echo check)
        self.user_speaking = False
        self.attentive_until = 0.0         # she listens without her name until then (after being called, or replying)
        self.loop: asyncio.AbstractEventLoop | None = None

    # ---------- plumbing ----------
    async def send(self, msg: dict):
        data = json.dumps(msg)
        for ws in list(self.clients):
            try:
                await ws.send(data)
            except Exception:
                self.clients.discard(ws)

    def send_threadsafe(self, msg: dict):
        if self.loop:
            asyncio.run_coroutine_threadsafe(self.send(msg), self.loop)

    async def set_state(self, s: str):
        if s != self.state:
            self.state = s
            await self.send({"type": "state", "value": s})

    # ---------- startup ----------
    async def load(self):
        await self.send({"type": "status", "text": "cargando voz y oído…"})
        from .aec import EchoProcessor
        from .listen import Listener
        from .voice import Voice

        v = self.cfg["voice"]
        self.voice = await asyncio.get_running_loop().run_in_executor(
            self.tts_pool, lambda: Voice(v["name"], v["pitch"], v["formant"], v["effect"]))
        self.asr = self.voice.asr
        try:
            self.echo = EchoProcessor()
            self.echo.g2 = self.cfg["mic"].get("echo_gain")
            if self.echo.g2:
                self.echo.g2_n = 30
        except Exception as e:
            LOG.warning("echo cancellation unavailable: %s", e)
        self.listener = Listener(self.cfg["mic"], self._on_start, self._on_energy, self._on_end, echo=self.echo)
        self.listener.start()
        await self.set_state("idle")
        await self.send({"type": "status", "text": "lista"})
        LOG.info("ready")

    # ---------- how she is called ----------
    # mic.mode: "wake"   only when you start with her name;
    #           "hybrid" her name, and after she answers she keeps listening a few seconds (mic.follow_up_s);
    #           "open"   everything you say is for her.
    # In every mode her name interrupts her while she talks.
    @property
    def mode(self) -> str:
        return self.cfg["mic"].get("mode", "hybrid")

    def attentive(self) -> bool:
        return self.mode == "open" or time.perf_counter() < self.attentive_until

    async def set_attention(self, seconds: float):
        self.attentive_until = time.perf_counter() + seconds if seconds > 0 else 0.0
        await self.send({"type": "attention", "on": seconds > 0, "seconds": seconds})

    # ---------- listening (called from the VAD thread) ----------
    def _on_start(self):
        self.user_speaking = True
        self.user_start_t = time.perf_counter()
        self.send_threadsafe({"type": "user_start"})
        if self.state in ("speaking", "thinking"):
            asyncio.run_coroutine_threadsafe(self._maybe_barge_in(), self.loop)
        elif self.state == "idle" and self.attentive():
            asyncio.run_coroutine_threadsafe(self.set_state("listening"), self.loop)

    def _on_energy(self, e: float):
        self.send_threadsafe({"type": "user_energy", "value": round(e, 3)})

    def _on_end(self, pcm, info=None):
        self.user_speaking = False
        info = info or {}
        if self.mode != "open":       # the words decide (see _segment)
            asyncio.run_coroutine_threadsafe(self._segment(pcm, info.get("ref"), info), self.loop)
            return
        if pcm is not None and info.get("playing") and info.get("kept", 1) < self.cfg["mic"].get("echo_kept_min", 0.35):
            LOG.info("echo segment dropped (suppressed) kept=%s", info.get("kept"))
            pcm = None
        elif pcm is not None and info.get("playing") and info.get("person", 1) < 0.3:
            LOG.info("echo segment dropped (no louder than the PC's echo) %s", {k: v for k, v in info.items() if k != "ref"})
            pcm = None
        asyncio.run_coroutine_threadsafe(self._segment(pcm, info.get("ref"), info), self.loop)

    async def _maybe_barge_in(self):
        mode = self.cfg["mic"].get("barge_in", "smart")
        if mode == "off":
            return
        if self.mode != "open":
            await self._barge_in_by_name()
            return
        if mode == "smart":
            await asyncio.sleep(0.5)
            if not self.user_speaking or self.state not in ("speaking", "thinking"):
                return
            if 0 <= self.user_start_t - getattr(self, "utt_started", -9) < 0.7:
                LOG.info("barge-in ignored (heard as her sentence was starting)")
                return
            frac = self.listener.person_fraction()
            if frac < 0.5:
                LOG.info("barge-in ignored (no louder than her echo, %.2f)", frac)
                return
            pcm = self.listener.peek()
            text = await self._transcribe(pcm)
            if not self._is_user(text):
                LOG.info("barge-in ignored (her own words): %r", text)
                return
            ref = self.listener.peek_ref(len(pcm))
            if ref is not None:
                played = await self._transcribe(ref)
                if self._similar(text, played) >= self.cfg["mic"].get("echo_text_sim", 0.6):
                    LOG.info("barge-in ignored (same words as the PC): %r ~ %r", text, played)
                    return
        LOG.info("barge-in%s", f": {text!r}" if mode == "smart" else "")
        await self.interrupt()

    async def _barge_in_by_name(self):
        """While she talks, only her name stops her: look at what you have said so far, a few times."""
        name = self.cfg["avatar"]["name"]
        for wait in (0.5, 0.4, 0.5):
            await asyncio.sleep(wait)
            if not self.user_speaking or self.state not in ("speaking", "thinking"):
                return
            pcm = self.listener.peek()
            text = await self._transcribe(pcm)
            yes, _ = called(text, name)
            if not yes:
                continue
            if not self._is_user(text):
                LOG.info("name heard, but in her own words: %r", text)
                return
            ref = self.listener.peek_ref(len(pcm))
            if ref is not None:
                played = await self._transcribe(ref)
                keys = {sound_key(w) for w in re.findall(r"\w+", name)}
                if any(sound_key(w) in keys for w in re.findall(r"\w+", played)):
                    LOG.info("name heard, but it was the PC: %r ~ %r", text, played)
                    return
            LOG.info("barge-in by name: %r", text)
            await self.interrupt()
            await self.set_state("listening")
            await self.set_attention(8)
            return

    def _is_user(self, text: str) -> bool:
        """False when the words are hers: what she is saying now or said earlier in this reply."""
        if not re.findall(r"\w+", text):
            return False
        said = " ".join(self.spoken + [self.current_text])
        return self._similar(text, said) < 0.6 if said.strip() else True

    async def _transcribe(self, pcm) -> str:
        if pcm is None or len(pcm) < 1600:
            return ""
        return (await asyncio.get_running_loop().run_in_executor(
            self.cpu_pool, lambda: self.asr.recognize(pcm, sample_rate=16000))).strip()

    @staticmethod
    def _similar(a: str, b: str) -> float:
        wa, wb = re.findall(r"\w+", a.lower()), re.findall(r"\w+", b.lower())
        if not wa or not wb:
            return 0.0
        # share of the heard words that also sound on the PC (order-tolerant), and the plain sequence ratio
        hits = sum(1 for w in wa if w in set(wb)) / len(wa)
        return max(hits, difflib.SequenceMatcher(None, " ".join(wa), " ".join(wb)).ratio())

    async def _segment(self, pcm, ref=None, info=None):
        """One stretch of speech: transcribe it, decide if it is for her, and log why (logs/core.log, «heard»)."""
        info = {k: v for k, v in (info or {}).items() if k != "ref"}
        if pcm is None:
            if self.state == "listening":
                await self.set_state("idle")
            return
        t0 = time.perf_counter()
        busy = self.state in ("speaking", "thinking")
        text = await self._transcribe(pcm)
        stt_ms = round(1000 * (time.perf_counter() - t0))
        played = await self._transcribe(ref) if (text and ref is not None) else ""
        sim = self._similar(text, played) if played else 0.0
        yes, rest = called(text, self.cfg["avatar"]["name"])
        name_keys = {sound_key(w) for w in re.findall(r"\w+", self.cfg["avatar"]["name"])}
        name_on_pc = any(sound_key(w) in name_keys for w in re.findall(r"\w+", played))
        verdict = self._decide(text, played, sim, yes, rest, busy, name_on_pc)
        LOG.info("heard %r | pc %r | sim %.2f %s | state %s attentive %s | -> %s",
                 text, played, sim, info, self.state, self.attentive(), verdict)
        if verdict != "turn" and verdict != "called" and verdict != "stop":
            if self.state == "listening" and not self.attentive():
                await self.set_state("idle")
            return
        if verdict == "called":                # just her name: she waits for what you want
            await self.interrupt()
            await self.set_state("listening")
            await self.set_attention(8)
            return
        await self.set_attention(0)
        if verdict == "stop":
            await self.interrupt()
            await self.set_state("idle")
            return
        LOG.info("user: %r (stt %d ms)", text, stt_ms)
        await self.send({"type": "user_text", "text": text, "stt_ms": stt_ms})
        await self.start_turn(text, t_user_end=t0, stt_ms=stt_ms)

    def _decide(self, text, played, sim, yes, rest, busy, name_on_pc) -> str:
        if not text or not re.search(r"\w", text):
            return "empty"
        if busy and not self._is_user(text):
            return "her own words"
        named = yes and not name_on_pc            # her name, and not because the PC said it
        if sim >= self.cfg["mic"].get("echo_text_sim", 0.6) and not named:
            return "the PC"
        if self.mode == "open":
            if busy and self.cfg["mic"].get("barge_in", "smart") == "off":
                return "busy"
            return "stop" if is_stop(text) else "turn"
        if named:
            if not rest:
                return "called"
            return "stop" if is_stop(rest) else "turn"
        if busy or not self.attentive():
            return "not for her"
        return "stop" if is_stop(text) else "turn"

    # ---------- turns ----------
    async def interrupt(self):
        if self.turn and not self.turn.done():
            self.turn.cancel()
        if self.pending or self.state == "speaking":
            await self.send({"type": "stop"})
        if self.spoken:
            self.history.append({"role": "assistant", "content": " ".join(self.spoken) + " …"})
            self.spoken = []
        self.pending.clear()
        self.unplayed.clear()
        self.current_text = ""

    async def start_turn(self, text: str, t_user_end: float | None = None, stt_ms: int = 0):
        await self.interrupt()
        self.turn_id += 1
        self.turn = asyncio.create_task(self._respond(text, self.turn_id, t_user_end or time.perf_counter(), stt_ms))

    async def _respond(self, text: str, tid: int, t0: float, stt_ms: int):
        lat = {"stt_ms": stt_ms}
        await self.set_state("thinking")
        self.history.append({"role": "user", "content": text})
        n = self.cfg["llm"]["history_turns"] * 2
        msgs = [{"role": "system", "content": cfgmod.system_prompt(self.cfg)}] + self.history[-n:]
        q: asyncio.Queue = asyncio.Queue()
        speaker = asyncio.create_task(self._speak_worker(q, tid, t0, lat))
        reply = []
        try:
            buf, emotion, first = "", "neutral", True
            async for piece in self._llm_stream(msgs):
                if "first_token_ms" not in lat:
                    lat["first_token_ms"] = round(1000 * (time.perf_counter() - t0))
                buf += piece
                while True:
                    m = END_RE.search(buf)
                    if not m and first and len(buf) > 40:
                        m = SOFT_RE.search(buf, 25)       # get the first audio out sooner
                    if not m:
                        break
                    sent, buf = buf[: m.end()].strip(), buf[m.end():]
                    emotion, sent = self._take_tags(sent, emotion)
                    if sent:
                        reply.append(f"[{emotion}] {sent}")
                        await q.put((emotion, sent))
                        first = False
            emotion, rest = self._take_tags(buf, emotion)
            if rest.strip():
                reply.append(f"[{emotion}] {rest.strip()}")
                await q.put((emotion, rest.strip()))
            await q.put(None)
            await speaker
            self.history.append({"role": "assistant", "content": " ".join(reply)})
            LOG.info("reply: %s", " ".join(reply))
            self.spoken = []
            LOG.info("latency %s", lat)
            await self.send({"type": "latency", **lat})
            if self.echo is not None and self.echo.g2:
                self.cfg["mic"]["echo_gain"] = round(self.echo.g2, 5)
                cfgmod.save(self.cfg)
        except asyncio.CancelledError:
            speaker.cancel()
            raise
        except Exception as e:
            speaker.cancel()
            LOG.exception("turn failed")
            await self.send({"type": "error", "text": str(e)})
            await self.set_state("idle")

    def _take_tags(self, s: str, emotion: str):
        tags = TAG_RE.findall(s)
        for t in tags:
            if t.lower() in TAGS:
                emotion = t.lower()
        return emotion, clean_text(TAG_RE.sub("", s))

    async def _speak_worker(self, q: asyncio.Queue, tid: int, t0: float, lat: dict):
        loop = asyncio.get_running_loop()
        from .voice import STYLE_FOR_EMOTION
        while True:
            item = await q.get()
            if item is None:
                break
            emotion, sent = item
            u = await loop.run_in_executor(self.tts_pool, lambda: self.voice.say(sent, STYLE_FOR_EMOTION.get(emotion, "cheerful")))
            if tid != self.turn_id:
                return
            LOG.info("tts %r: %s", sent[:40], u.timings)
            self.utt_seq += 1
            uid = self.utt_seq
            self.pending.add(uid)
            pcm16 = (np.clip(u.pcm, -1, 1) * 32767).astype(np.int16).tobytes()
            if "first_audio_ms" not in lat:
                lat["first_audio_ms"] = round(1000 * (time.perf_counter() - t0))
                lat["first_tts_ms"] = u.timings["tts_ms"] + u.timings["post_ms"]
            msg = {"type": "utterance", "id": uid, "turn": tid, "emotion": emotion, "text": sent,
                   "sample_rate": u.sample_rate, "visemes": u.visemes, "pcm16": base64.b64encode(pcm16).decode()}
            self.unplayed[uid] = msg
            await self.send(msg)
        # wait until everything sent has been played
        while self.pending and tid == self.turn_id:
            await asyncio.sleep(0.05)
        if tid == self.turn_id:
            await self.set_state("idle")
            if self.mode == "hybrid":
                await self.set_attention(self.cfg["mic"].get("follow_up_s", 8))

    async def _llm_stream(self, msgs):
        c = self.cfg["llm"]
        body = {"model": c["model"], "messages": msgs, "stream": True,
                "temperature": c["temperature"], "max_tokens": c["max_tokens"]}
        await self._ensure_llm()
        async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5)) as cli:
            async with cli.stream("POST", c["url"].rstrip("/") + "/chat/completions", json=body) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        delta = json.loads(data)["choices"][0]["delta"]
                    except (ValueError, KeyError, IndexError):
                        continue
                    if delta.get("content"):
                        yield delta["content"]

    async def _ensure_llm(self):
        url = self.cfg["llm"]["url"].rstrip("/") + "/models"
        async with httpx.AsyncClient(timeout=3) as cli:
            try:
                (await cli.get(url)).raise_for_status()
                return
            except Exception:
                pass
            cmd = self.cfg["llm"].get("start_command")
            if not cmd or not Path(cmd).exists():
                raise RuntimeError("El servidor del LLM no responde en " + url)
            await self.send({"type": "status", "text": "arrancando el LLM…"})
            subprocess.Popen(["wscript.exe", cmd], cwd=str(Path(cmd).parent))
            for _ in range(60):
                await asyncio.sleep(1)
                try:
                    (await cli.get(url)).raise_for_status()
                    return
                except Exception:
                    pass
            raise RuntimeError("El LLM no arrancó")

    # ---------- app messages ----------
    async def handle(self, ws):
        self.clients.add(ws)
        await ws.send(json.dumps({"type": "hello", "state": self.state, "config": self.cfg}))
        if self.unplayed:          # a new window while she talks: go on from the sentence she was saying
            LOG.info("new window: sending again %d sentences", len(self.unplayed))
            for msg in list(self.unplayed.values()):
                await ws.send(json.dumps(msg))
        try:
            async for raw in ws:
                m = json.loads(raw)
                t = m.get("type")
                if t == "playback_started":
                    self.utt_started = time.perf_counter()
                    u_text = m.get("text")
                    if u_text:
                        self.current_text = u_text
                        if m.get("id") not in self.started:
                            self.spoken.append(u_text)
                    self.started.add(m.get("id"))
                    await self.set_state("speaking")
                elif t == "playback_ended":
                    self.pending.discard(m.get("id"))
                    self.unplayed.pop(m.get("id"), None)
                elif t == "text":
                    await self.set_attention(0)
                    await self.send({"type": "user_text", "text": m["text"]})
                    await self.start_turn(m["text"])
                elif t == "interrupt":
                    await self.interrupt(); await self.set_state("idle")
                elif t == "mute":
                    if self.listener:
                        self.listener.muted = bool(m.get("on"))
                    await self.send({"type": "muted", "value": bool(m.get("on"))})
                elif t == "get_config":
                    await ws.send(json.dumps({"type": "config", "config": self.cfg}))
                elif t == "set_config":
                    old_dev = self.cfg["mic"].get("device")
                    self.cfg = cfgmod.update(self.cfg, m.get("patch", {}))
                    if self.listener:
                        self.listener.cfg = self.cfg["mic"]
                        if self.cfg["mic"].get("device") != old_dev:     # another microphone: reopen
                            self.listener.stop()
                            from .listen import Listener
                            self.listener = Listener(self.cfg["mic"], self._on_start, self._on_energy, self._on_end, echo=self.echo)
                            self.listener.start()
                    if self.voice:
                        v = self.cfg["voice"]
                        self.voice.voice, self.voice.pitch, self.voice.formant, self.voice.effect = v["name"], v["pitch"], v["formant"], v["effect"]
                    await self.send({"type": "config", "config": self.cfg})
                elif t == "clear_history":
                    self.history.clear()
                elif t == "list_devices":
                    import sounddevice as sd
                    devs = [{"index": i, "name": d["name"]} for i, d in enumerate(sd.query_devices())
                            if d["max_input_channels"] > 0 and d["hostapi"] == sd.default.hostapi]
                    await ws.send(json.dumps({"type": "devices", "devices": devs}))
                elif t == "list_models":
                    try:
                        async with httpx.AsyncClient(timeout=3) as cli:
                            r = await cli.get(self.cfg["llm"]["url"].rstrip("/") + "/models")
                            ids = [x["id"] for x in r.json().get("data", [])]
                    except Exception as e:
                        ids = []
                    await ws.send(json.dumps({"type": "models", "models": ids}))
                elif t == "say":
                    await self.interrupt()
                    self.turn_id += 1
                    q: asyncio.Queue = asyncio.Queue()
                    await q.put((m.get("emotion", "happy"), m["text"])); await q.put(None)
                    self.turn = asyncio.create_task(self._speak_worker(q, self.turn_id, time.perf_counter(), {}))
        finally:
            self.clients.discard(ws)

    async def main(self):
        self.loop = asyncio.get_running_loop()
        async with websockets.serve(self.handle, HOST, PORT, max_size=32 * 1024 * 1024):
            LOG.info("listening on ws://%s:%d", HOST, PORT)
            await self.load()
            await asyncio.Future()


def run():
    logdir = cfgmod.ROOT / "logs"
    logdir.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(logdir / "core.log", encoding="utf-8"), logging.StreamHandler()])
    asyncio.run(Core().main())


if __name__ == "__main__":
    run()
