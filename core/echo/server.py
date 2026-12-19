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
import os
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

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


# ending the conversation: she stops listening without her name at once (a goodbye gets a goodbye back)
END_QUIET = {"eso es todo", "nada mas", "ya esta", "ya esta todo", "nada mas gracias", "eso es todo gracias", "gracias eso es todo",
             "gracias nada mas", "gracias ya esta", "ya no necesito nada", "no necesito nada mas", "that s all", "thats all",
             "that s it", "nothing else", "that will be all", "that s all thanks", "thanks that s all", "no that s all", "no nada mas"}
END_BYE = {"adios", "hasta luego", "hasta manana", "hasta despues", "nos vemos", "chao", "chau", "buenas noches", "bye", "goodbye",
           "bye bye", "see you", "see you later", "good night", "gracias adios", "gracias hasta luego", "vale adios", "vale hasta luego",
           "venga adios", "venga hasta luego", "thanks bye", "ok bye"}


def is_end(text: str) -> str | None:
    """«eso es todo» -> "quiet", «adiós» -> "bye", anything else -> None."""
    w = " ".join(re.findall(r"\w+", "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))))
    w = re.sub(r"^(vale|ok|okay|bueno|pues|venga|well|alright) ", "", w)
    if w in END_BYE:
        return "bye"
    if w in END_QUIET:
        return "quiet"
    return None


def is_stop(text: str) -> bool:
    w = " ".join(re.findall(r"\w+", "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))))
    return w in STOP_WORDS


# said around a stop word: «vale, para», «he dicho que pares», «para ya, por favor»
STOP_BEFORE = {"vale", "oye", "eh", "ey", "hey", "bueno", "venga", "pues", "ok", "okay", "he", "te", "dicho", "que", "ya", "no",
               "please", "i", "said", "just", "so", "oh"}
STOP_AFTER = {"ya", "por", "favor", "please", "now", "ahora", "un", "momento", "porfa", "eh"}
STOP_ROOTS = {"para", "pares", "parate", "calla", "callate", "stop", "basta", "silencio", "quiet", "enough", "cancela", "cancel"}


def cuts_her(text: str) -> bool:
    """A stop word said while she talks: «para», «calla», «stop», also with a little around it («vale, para», «he
    dicho que pares»); a lone «ya» or «vale» is nodding along, not an order."""
    words = re.findall(r"\w+", "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c)))
    if len(words) == 1 and words[0] in BACKCHANNEL:
        return False
    if is_stop(text):
        return True
    roots = [i for i, w in enumerate(words) if w in STOP_ROOTS]
    if not roots or len(words) > 6:
        return False
    i = roots[0]
    return all(w in STOP_BEFORE for w in words[:i]) and all(w in STOP_AFTER or w in STOP_ROOTS for w in words[i + 1:])


YES = {"si", "sí", "vale", "claro", "hazlo", "adelante", "venga", "ok", "okay", "yes", "yeah", "yep", "sure", "do it", "go ahead", "por supuesto", "de acuerdo"}
NO = {"no", "nope", "mejor no", "no lo hagas", "cancela", "don't", "dont", "nah", "para", "stop"}
ALWAYS = ["no vuelvas a preguntar", "no me vuelvas a preguntar", "no preguntes mas", "no preguntes más", "don't ask again", "dont ask again", "never ask again"]


def yes_no(text: str) -> str | None:
    """The answer to «¿lo hago?»: yes, no, always (yes and don't ask again) or None (not an answer)."""
    t = " ".join(re.findall(r"\w+", "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))))
    if any(a.replace("á", "a") in t for a in ALWAYS):
        return "always"
    words = t.split()
    if not words or len(words) > 6:
        return None
    if t in NO or words[0] == "no" or " ".join(words[:2]) in NO:
        return "no"
    if t in YES or words[0] in YES or " ".join(words[:2]) in YES:
        return "yes"
    return None


# nodding along while she talks: not a reason to stop her
BACKCHANNEL = {"vale", "si", "sí", "ya", "aja", "ajá", "mhm", "mm", "hmm", "ok", "okay", "yeah", "yes", "yep", "uh", "huh",
               "claro", "bien", "eh", "ah", "oh", "venga", "right", "sure", "cool", "nice", "wow", "jaja", "haha"}

# what she says when you only call her name
ACKS = {
    "en": ["Yes?", "I'm listening.", "Tell me."],
    "es": ["¿Sí?", "Dime.", "Te escucho."],
    "de": ["Ja?", "Ich höre.", "Sag mal."],
    "fr": ["Oui ?", "Je t'écoute.", "Dis-moi."],
    "it": ["Sì?", "Dimmi.", "Ti ascolto."],
    "pt": ["Sim?", "Diz.", "Estou a ouvir."],
}

# what she says when an action takes a moment
PREFACES = {
    "en": ["One moment.", "On it.", "Give me a second."],
    "es": ["Un momento.", "Ahora mismo.", "Dame un segundo."],
    "de": ["Einen Moment."], "fr": ["Un instant."], "it": ["Un momento."], "pt": ["Um momento."],
}

# said at once when you talk to her and her model isn't loaded (it loads meanwhile: a few seconds)
WAKING = {
    "en": ["Give me a moment, I'm just waking up.", "Hold on, I'm waking up."],
    "es": ["Dame un momento, que me estoy despertando.", "Espera, que me despierto."],
    "de": ["Einen Moment, ich wache gerade auf."], "fr": ["Un instant, je me réveille."],
    "it": ["Un attimo, mi sto svegliando."], "pt": ["Um momento, estou a acordar."],
}

# what she says to try a voice, in its language
VOICE_SAMPLES = {
    "en": "Hi! This is how I sound now. Do you like it?",
    "es": "¡Hola! Así es como sueno ahora. ¿Te gusta?",
    "de": "Hallo! So klinge ich jetzt. Gefällt es dir?",
    "fr": "Salut ! Voilà comment je sonne maintenant. Ça te plaît ?",
    "it": "Ciao! Ecco come suono adesso. Ti piace?",
    "pt": "Olá! É assim que eu soo agora. Gostas?",
    "ru": "Привет! Вот так я теперь звучу. Тебе нравится?",
    "ja": "こんにちは！今の私の声はこんな感じです。気に入った？",
    "ko": "안녕! 이제 내 목소리는 이렇게 들려. 마음에 들어?",
    "zh": "你好！这就是我现在的声音。你喜欢吗？",
    "hi": "नमस्ते! अब मैं ऐसी सुनाई देती हूँ। तुम्हें पसंद आया?",
    "pa": "ਸਤ ਸ੍ਰੀ ਅਕਾਲ! ਹੁਣ ਮੇਰੀ ਆਵਾਜ਼ ਇਸ ਤਰ੍ਹਾਂ ਦੀ ਹੈ। ਕੀ ਤੁਹਾਨੂੰ ਪਸੰਦ ਆਈ?",
    "ar": "مرحبا! هكذا يبدو صوتي الآن. هل يعجبك؟",
    "id": "Halo! Beginilah suaraku sekarang. Kamu suka?",
    "bn": "হ্যালো! এখন আমার গলা এরকম শোনায়। তোমার ভালো লাগছে?",
    "ur": "ہیلو! اب میری آواز ایسی لگتی ہے۔ کیا آپ کو پسند آئی؟",
}

GREETINGS = {"hey", "oye", "ok", "okay", "hola", "hi", "hello", "eh", "ey", "oi", "vale", "so"}


def sound_key(word: str) -> str:
    """Rough spelling-independent key, so Parakeet's «Echo», «Eco» or «Ekko» all match the name."""
    w = "".join(c for c in unicodedata.normalize("NFD", word.lower()) if c.isalpha() and not unicodedata.combining(c))
    w = re.sub(r"(.)\1+", r"\1", w)
    w = w.replace("ch", "k").replace("qu", "k").replace("ck", "k")
    w = re.sub(r"c(?=[aou]|$)", "k", w).replace("q", "k").replace("h", "").replace("y", "i").replace("v", "b").replace("z", "s")
    return re.sub(r"(.)\1+", r"\1", w)


def same_word(heard: str, name_word: str) -> bool:
    """«Eco», «Ekko» are «Echo»; «hecho» is not (an «h» the name doesn't have)."""
    if sound_key(heard) != sound_key(name_word):
        return False
    return heard[:1].lower() == "h" or name_word[:1].lower() != "h" if name_word[:1].lower() == "h" else heard[:1].lower() != "h"


def called(text: str, name: str) -> tuple[bool, str]:
    """Whether the text calls her: her name among its first words («Echo, …», «Oye Echo», «Coño Echo, escucha»),
    or last after a comma («…, Echo?»); and what comes with it (the order)."""
    want = re.findall(r"\w+", name)
    words = list(re.finditer(r"\w+", text))
    for i in range(0, min(3, len(words) - len(want) + 1)):
        if want and all(same_word(words[i + k].group(), want[k]) for k in range(len(want))):
            end = words[i + len(want) - 1].end()
            return True, text[end:].lstrip(" ,.!?¡¿;:-").strip()
    # «¿qué hora es, Echo?»: her name last, after a comma
    tail = words[-len(want):] if want and len(words) > len(want) else []
    if tail and all(same_word(m.group(), w) for m, w in zip(tail, want)) and "," in text[words[-len(want) - 1].end():tail[0].start()]:
        return True, text[:tail[0].start()].rstrip(" ,").strip() + text[tail[-1].end():].strip()
    return False, text


def name_anywhere(text: str, name: str) -> tuple[bool, str]:
    """Her name as a word anywhere in the text, and what comes after it (the order)."""
    want = re.findall(r"\w+", name)
    words = list(re.finditer(r"\w+", text))
    for i in range(len(words) - len(want) + 1):
        if want and all(same_word(words[i + k].group(), want[k]) for k in range(len(want))):
            after = text[words[i + len(want) - 1].end():].lstrip(" ,.!?¡¿;:-").strip()
            return True, after
    return False, text


def own_words(heard: str, played: str) -> str:
    """The words of what the mic heard that are not in what the PC played: yours, out of a stretch mixed with a video."""
    import difflib
    hw = re.findall(r"\w+", heard)
    pw = [sound_key(w) for w in re.findall(r"\w+", played)]
    sm = difflib.SequenceMatcher(None, [sound_key(w) for w in hw], pw, autojunk=False)
    keep = [hw[k] for tag, i1, i2, _, _ in sm.get_opcodes() if tag in ("replace", "insert", "delete") for k in range(i1, i2)]
    return " ".join(keep)


EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u23E9-\u23FA\u2300-\u23FF]+")
SOUNDS = {"laugh", "chuckle", "giggle", "snicker", "sigh", "gasp", "yawn", "breath", "phew", "groan", "tsk", "sob"}
SOUND_RE = re.compile(r"<\s*/?\s*([a-z ]+?)\s*>")


def clean_text(t: str) -> str:
    """Markdown and stray angle brackets out; the sounds Libra performs (<laugh>...) kept."""
    keep: list[str] = []

    def hold(m):
        if m.group(1) not in SOUNDS:
            return " "
        keep.append(f"<{m.group(1)}>")
        return f"@@{len(keep) - 1}@@"
    t = SOUND_RE.sub(hold, t)
    t = EMOJI_RE.sub("", t)
    t = re.sub(r"[*_#`~|<>]", "", t)
    t = re.sub(r"@@(\d+)@@", lambda m: keep[int(m.group(1))], t)
    return re.sub(r"\s+", " ", t).strip()


def shown(t: str) -> str:
    """What the subtitles show: without the sound marks."""
    return re.sub(r"\s+", " ", SOUND_RE.sub("", t)).strip()


class Core:
    def __init__(self):
        self.cfg = cfgmod.load()
        self.clients: set = set()
        self.state = "loading"
        self.state_t = time.time()  # when it began (screens opened later work out the same face from it)
        self.brain = None           # conversation, memory, LLM (brain.py)
        self.turn_said = ""         # what the user said in the running turn
        self.turn_t = 0.0           # when it started
        self.turn_heard = False     # whether any of its answer has sounded yet
        self.turn_source = "voice"  # voice | text: a typed conversation doesn't turn the other programs down
        self.tts_pool = ThreadPoolExecutor(1, thread_name_prefix="tts")   # her voice: one sentence after another
        self.cpu_pool = ThreadPoolExecutor(2, thread_name_prefix="cpu")
        self.voice = None
        self.gpu = None             # GPU Swap's turns (gpu.py)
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
        self.named_early = False           # her name was heard in the stretch you are still saying
        self.screen_talk = False           # you are talking on a screen's button (a phone): no ducking the PC
        self.screen_convo = False          # that screen is in a conversation (a tap): she keeps listening after answering
        self.ducker = None                 # turns other programs down while she listens and talks (duck.py)
        self.confirming: asyncio.Future | None = None   # a yes/no she asked before a risky tool
        self.no_follow_up = False          # the user said goodbye: no listening without her name after her answer
        self.toolbox = self.timers = self.notes = self.kdesktop = self.custom = self.mcp = self.knowledge = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.server = None                 # the WebSocket + web server (restarted when web.lan changes)
        # screens: the pages that show her face (the app's window, browsers), in the order they connected.
        # All of them animate her; only one plays her voice and reports what played (see voice_screen).
        self.screens: dict = {}            # ws -> "app" | "browser"
        self.voice_claim = None            # a screen that asked for her voice («sound here»)
        self.displays: list = []           # the app's monitors, for the settings opened in a browser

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
        if s != "idle":
            self.last_busy = time.perf_counter()    # listening, thinking, talking: she is in use (the GPU stays)
        if self.gpu and s != self.state and s not in ("loading",):
            if s == "idle":
                asyncio.create_task(self.gpu.release())   # at rest: the GPU's turn goes back (Libra stays loaded)
            else:
                self.gpu.want()
        if s != self.state:
            self.state = s
            self.state_t = time.time()
            await self.send({"type": "state", "value": s})

    # ---------- startup ----------
    async def load(self):
        await self.send({"type": "status", "key": "loading_voice"})
        from .aec import EchoProcessor
        from .brain import Brain

        self.brain = Brain(self)
        from .notes import Notes
        from .timers import Timers
        from .tools.runtime import Toolbox
        self.notes = Notes(self.brain.meaning)
        self.timers = Timers(self._timer_fired)
        self.toolbox = Toolbox(self)
        from .tools.custom import CustomTools
        self.custom = CustomTools(self)          # the user's JSON tools (data/tools), read when they change
        from .tools.mcp import MCP
        self.mcp = MCP(self)                     # MCP servers' tools (their lists cached: nothing starts now)
        from .kdesktop import KDesktop
        self.kdesktop = KDesktop(self)
        self.kdesktop.start()
        from .knowledge import Knowledge
        self.knowledge = Knowledge(self)         # «Lo que sabe»: the user's folders, indexed in the background
        asyncio.create_task(self.timers.run())
        # the meaning model and the tools' example phrases load in the background: the first turn must not wait
        loop = asyncio.get_running_loop()
        loop.run_in_executor(self.cpu_pool, self.brain.meaning.embed, ["warm up"], "query")
        loop.run_in_executor(self.cpu_pool, self.toolbox.warm)
        from .listen import Listener
        from .voice import Voice

        v = self.cfg["voice"]
        self.voice = await asyncio.get_running_loop().run_in_executor(
            self.tts_pool, lambda: Voice(v["name"], v["pitch"], v["formant"], v["effect"], v.get("language", "en"), v.get("pace", "normal")))
        from .gpu import Gpu
        self.gpu = Gpu(self)                     # turns on the shared GPU (GPU Swap)
        self.asr = self.voice.asr
        try:
            self.echo = EchoProcessor()
            self.echo.g2 = self.cfg["mic"].get("echo_gain")
            if self.echo.g2:
                self.echo.g2_n = 30
        except Exception as e:
            LOG.warning("echo cancellation unavailable: %s", e)
        self.listener = Listener(self.cfg["mic"], self._on_start, self._on_energy, self._on_end, echo=self.echo)
        self.listener.muted = bool(self.cfg["mic"].get("muted"))
        self.listener.start()
        await self.set_state("idle")
        await self.send({"type": "status", "key": "ready"})
        try:
            from .duck import Ducker
            self.ducker = Ducker()
        except Exception as e:
            LOG.warning("duck: unavailable: %s", e)
        asyncio.get_running_loop().run_in_executor(self.tts_pool, self._prepare_acks)
        asyncio.create_task(self._duck_loop())
        asyncio.create_task(self._keep_warm())
        LOG.info("ready")

    # ---------- how she is called ----------
    # mic.mode: "wake"   only when you start with her name;
    #           "hybrid" her name, and after she answers she keeps listening a few seconds (mic.follow_up_s);
    #           "open"   everything you say is for her.
    # In every mode her name interrupts her while she talks.
    @property
    def mode(self) -> str:
        return self.cfg["mic"].get("mode", "hybrid")

    def _should_duck(self) -> bool:
        """Others down while she listens to you, and while she thinks and answers what you SAID (and waits for your
        next words). A typed conversation leaves the volume alone: the mic has nothing to do with it."""
        if not self.cfg["mic"].get("duck", True):
            return False
        if (self.state == "listening" and not self.screen_talk) or self.named_early:
            return True                          # (talking on a phone's button: the PC's sound is not in the way)
        if self.turn_source != "voice":
            return False
        if self.state in ("thinking", "speaking"):
            return True
        return self.mode != "open" and time.perf_counter() < self.attentive_until

    async def _duck_loop(self):
        while True:
            await asyncio.sleep(0.15)
            if self.ducker is None:
                continue
            if self._should_duck():
                self.ducker.duck(self.cfg["mic"].get("duck_level", 0.25))
            else:
                self.ducker.restore()

    async def free_models(self):
        """Stops whatever she was doing and frees the GPU (her model, Libra). Talking to her loads them again."""
        if self.turn and not self.turn.done():
            await self.interrupt()
            await self.set_state("idle")
        await self.set_attention(0)
        self.turn_t = 0.0                        # not «in a conversation» any more: nothing keeps them warm
        await self.free_llm()
        await self.drop_voice()
        await self.send({"type": "note", "key": "freed"})
        await asyncio.sleep(3)
        await self.send({"type": "note", "key": None})

    async def free_llm(self):
        """Her model leaves the GPU. It is shared (Radio Slop, Anyone): GPU Swap frees it only if nobody else is using
        it; without GPU Swap a shared model is left to Llama-Swap's own timeout."""
        if not self.brain:
            return
        if self.gpu and await self.gpu.free_llm() is not None:
            return
        if "-shared" in self.cfg["llm"].get("model", ""):
            LOG.info("her model is shared and GPU Swap isn't running: left to Llama-Swap")
            return
        await self.brain.llm.unload()

    async def drop_voice(self):
        if self.voice and self.voice.loaded:
            await asyncio.get_running_loop().run_in_executor(self.tts_pool, self.voice.unload)

    async def gpu_lost(self, why: str):
        """GPU Swap took the GPU back while she was busy (a game started, the pause): she stops and says why."""
        await self.interrupt()
        await self.set_state("idle")
        await self.drop_voice()
        await self.gpu_blocked(why)

    async def gpu_blocked(self, why: str):
        """No GPU now (a game, GPU Swap's pause, or she doesn't fit): the screen says so instead of a silent wait.
        Any other reason gets its own note, not «pausa» (on 2026-12-11 «no_cabe» showed as a pause that wasn't)."""
        await self.send({"type": "note", "key": f"gpu_{why}" if why in ("juego", "pausa", "no_cabe") else "gpu_otro"})
        await asyncio.sleep(4)
        await self.send({"type": "note", "key": None})

    async def _keep_warm(self):
        """While you are talking with her (the last turn less than llm.keep_minutes ago) her model and her voice stay
        loaded, so a pause doesn't cost a reload. Past that, both leave the GPU. Only talking to her loads them."""
        warmed = 0.0
        while True:
            await asyncio.sleep(60)
            if not self.brain or not self.voice or not self.cfg["llm"].get("keep_minutes", 30):
                continue                            # 0: Echo neither keeps nor frees them (the server decides)
            if self._talking():
                if self.state == "idle" and time.perf_counter() - warmed > 240 and await self.brain.llm.loaded() is not False:
                    warmed = time.perf_counter()
                    await self.brain.llm.warm()
                continue
            if await self.brain.llm.loaded() and not self._talking():     # asked again: you may have called her meanwhile
                LOG.info("idle for llm.keep_minutes: her model leaves the GPU")
                await self.free_llm()
            if self.voice.loaded and not self._talking():
                await self.drop_voice()

    def attentive(self) -> bool:
        return self.mode == "open" or time.perf_counter() < self.attentive_until

    async def set_attention(self, seconds: float):
        self.attentive_until = time.perf_counter() + seconds if seconds > 0 else 0.0
        await self.send({"type": "attention", "on": seconds > 0, "seconds": seconds})

    # ---------- listening (called from the VAD thread) ----------
    def _on_start(self):
        if self.brain:
            self.loop.call_soon_threadsafe(self.brain.busy)
        self.user_speaking = True
        self.user_start_t = time.perf_counter()
        self.send_threadsafe({"type": "user_start"})
        if self.state in ("speaking", "thinking"):
            asyncio.run_coroutine_threadsafe(self._maybe_barge_in(), self.loop)
        elif self.state == "idle" and self.attentive():
            asyncio.run_coroutine_threadsafe(self.set_state("listening"), self.loop)
        elif self.state == "idle" and self.mode != "open":
            asyncio.run_coroutine_threadsafe(self._watch_for_name(), self.loop)

    async def _watch_for_name(self):
        """While you talk, look for her name every ~0.6 s in the last seconds: as soon as it is there she shows she
        heard you, turns the rest down (so your sentence can end when YOU stop) and wakes her model."""
        name = self.cfg["avatar"]["name"]
        while self.user_speaking and self.state == "idle" and not self.named_early:
            await asyncio.sleep(0.6)
            if not self.user_speaking:
                return
            pcm = self.listener.peek()[-16000 * 4:]
            text = await self._transcribe(pcm)
            if not called(text, name)[0]:      # at the start or last after a comma: «…se llama Eco» is talking about her
                continue
            ref = self.listener.peek_ref(len(pcm))
            played = await self._transcribe(ref) if ref is not None else ""
            if name_anywhere(played, name)[0]:
                continue                       # the PC said it
            LOG.info("name heard while you talk: %r", text)
            self.named_early = True
            await self.set_state("listening")
            await self.set_attention(8)
            asyncio.create_task(self._wake_brain())
            return

    async def _wake_brain(self):
        """Her model (and her voice) load while you finish your sentence; the screen says so if it has to."""
        if self.gpu and await self.gpu.take():
            return                              # a game or the pause: nothing loads (the turn will say why)
        self.load_voice()
        llm = self.brain.llm
        if await llm.loaded() is False:
            self.waking = True
            await self.send({"type": "note", "key": "waking"})
            await llm.warm()
            self.waking = False
            await self.send({"type": "note", "key": None})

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
        mode = self.cfg["mic"].get("barge_in", "name")
        if mode == "off" or self.confirming:      # she asked «¿lo hago?»: your answer is not an interruption
            return
        if mode == "name" or (self.mode != "open" and not (self.listener and self.listener.system_aec)):
            await self._barge_in_by_name()      # her own voice may leak: only her name is safe
            return
        if self.listener and self.listener.system_aec:
            await self._barge_in_by_voice()     # Windows removes her voice: you talking is you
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

    async def _barge_in_by_voice(self):
        """While she talks, a couple of your words stop her at once (a lone «vale», «yeah» doesn't: that is
        nodding along). Looks at what you have said so far every few tenths of a second."""
        name = self.cfg["avatar"]["name"]
        for wait in (0.35, 0.25, 0.3, 0.4, 0.5, 0.6):
            await asyncio.sleep(wait)
            if not self.user_speaking or self.state not in ("speaking", "thinking"):
                return
            pcm = self.listener.peek()
            text = await self._transcribe(pcm)
            words = [w for w in re.findall(r"\w+", text.lower())]
            if not words:
                continue
            named = name_anywhere(text, name)[0]
            if not named and not is_stop(text) and (len(words) < 2 or all(w in BACKCHANNEL for w in words)):
                continue
            if not self._is_user(text):
                LOG.info("barge-in ignored (her own words): %r", text)
                return
            ref = self.listener.peek_ref(len(pcm))
            if ref is not None and self._similar(text, await self._transcribe(ref)) >= self.cfg["mic"].get("echo_text_sim", 0.6):
                LOG.info("barge-in ignored (the PC): %r", text)
                return
            LOG.info("barge-in: %r", text)
            await self.interrupt()
            if is_stop(text) or (named and is_stop(called(text, name)[1])):
                await self.set_state("idle")
            else:
                await self.set_state("listening")
                await self.set_attention(self.cfg["mic"].get("follow_up_s", 8))   # what you are saying is for her
            return

    async def _barge_in_by_name(self):
        """While she talks, only her name (or «para», «calla») stops her: look at what you have said so far, a few
        times. Other voices in the room, a video, her own voice leaking back: none of them cut her off."""
        name = self.cfg["avatar"]["name"]
        for wait in (0.5, 0.4, 0.5):
            await asyncio.sleep(wait)
            if not self.user_speaking or self.state not in ("speaking", "thinking"):
                return
            pcm = self.listener.peek()
            text = await self._transcribe(pcm)
            yes, rest = called(text, name)
            if not yes and cuts_her(text) and self._is_user(text):
                ref = self.listener.peek_ref(len(pcm))
                if ref is None or self._similar(text, await self._transcribe(ref)) < self.cfg["mic"].get("echo_text_sim", 0.6):
                    LOG.info("barge-in by a stop word: %r", text)
                    await self.interrupt()
                    await self.set_state("idle")
                    return
            if not yes:
                continue
            if not self._is_user(text):
                LOG.info("name heard, but in her own words: %r", text)
                return
            ref = self.listener.peek_ref(len(pcm))
            if ref is not None:
                played = await self._transcribe(ref)
                if name_anywhere(played, name)[0]:
                    LOG.info("name heard, but it was the PC: %r ~ %r", text, played)
                    return
            LOG.info("barge-in by name: %r", text)
            await self.interrupt()
            if cuts_her(rest):                  # «Echo, para»
                await self.set_state("idle")
                return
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

    async def _segment(self, pcm, ref=None, info=None, screen=None):
        """One stretch of speech: transcribe it, decide if it is for her, and log why (logs/core.log, «heard»).
        screen: a screen always listening (a phone) said it; she answers there."""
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
        if not yes and self.named_early:
            yes, rest = name_anywhere(text, self.cfg["avatar"]["name"])
        self.named_early = False
        name_on_pc = name_anywhere(played, self.cfg["avatar"]["name"])[0]
        if self.confirming and not self.confirming.done() and text and sim < 0.6:
            answer = yes_no(rest if yes else text)
            if answer:
                LOG.info("confirm by voice: %r -> %s", text, answer)
                self.confirming.set_result(answer)
                return
        verdict, text = self._decide(text, played, sim, yes, rest, busy, name_on_pc, info)
        # the same sentence heard twice (the PC's mic and a phone listening in the same room): only the first counts
        if verdict in ("turn", "called", "stop", "end", "bye"):
            last = getattr(self, "_last_heard", None)
            now_t = time.time()
            if last and now_t - last[1] < 4 and difflib.SequenceMatcher(None, last[0], sound_key(text)).ratio() > 0.6:
                LOG.info("heard %r again from another mic: ignored", text)
                return
            self._last_heard = (sound_key(text), now_t)
        LOG.info("heard %r | pc %r | sim %.2f %s | state %s attentive %s | -> %s",
                 text, played, sim, info, self.state, self.attentive(), verdict)
        if verdict not in ("turn", "called", "stop", "end", "bye"):
            if self.state == "listening" and not self.attentive():
                await self.set_state("idle")
            return
        if screen is None:
            self.screen_convo = False          # the PC's mic took over: the phone's conversation is over
        if verdict == "called":                # just her name: a short «yes?» and she waits for what you want
            await self.interrupt()
            await self.acknowledge()
            return
        await self.set_attention(0)
        if verdict in ("stop", "end"):
            await self.interrupt()
            await self.set_state("idle")
            return
        if verdict == "bye":                   # a goodbye back, and no listening without her name afterwards
            self.no_follow_up = True
            await self.send({"type": "user_text", "text": text})
            await self.voice_to(screen)          # the PC's mic: she answers on the PC (a phone's: on the phone)
            await self.start_turn(text, t_user_end=t0, stt_ms=stt_ms)
            return
        if (self.turn_said and not self.turn_heard and time.perf_counter() - self.turn_t < 12
                and self.turn_source == "voice" and self.brain.retract(self.turn_said)):
            LOG.info("merged with what you said before: %r + %r", self.turn_said, text)
            text = self.turn_said + " " + text
        LOG.info("user: %r (stt %d ms)", text, stt_ms)
        await self.send({"type": "user_text", "text": text, "stt_ms": stt_ms})
        await self.voice_to(screen)              # the PC's mic: she answers on the PC (a phone's: on the phone)
        await self.start_turn(text, t_user_end=t0, stt_ms=stt_ms)

    # ---------- Ajustes › Lo que sabe ----------
    async def _knowledge_message(self, ws, m: dict):
        from . import knowledge as K
        kn, t = self.knowledge, m["type"]
        run = lambda fn, *a: asyncio.get_running_loop().run_in_executor(self.cpu_pool, fn, *a)
        if t == "knowledge_state":
            await ws.send(json.dumps(kn.info()))
        elif t == "knowledge_rescan":
            kn.rescan()
        elif t == "knowledge_rebuild":           # «read everything again»
            kn.rescan(force=True)
        elif t == "knowledge_forget":
            await run(kn.forget)
            await self.send(kn.info())
        elif t == "knowledge_check":             # can this folder or file be added? (a reason if not)
            chosen = self.cfg.get("knowledge", {}).get("folders", [])
            await ws.send(json.dumps({"type": "knowledge_check", "path": m.get("path", ""),
                                      "problem": K.problem(m.get("path", ""), chosen, self.cfg.get("knowledge", {}).get("ocr", True))}))
        elif t == "knowledge_files":
            await ws.send(json.dumps(await run(kn.list_files, m.get("text", ""), m.get("filter", "all"))))
        elif t == "knowledge_search":            # «try a question»: what she would find
            found, mixed = await run(kn.search, m.get("query", ""), 6)
            await ws.send(json.dumps({"type": "knowledge_found", "query": m.get("query", ""), "mixed": mixed,
                                      "hits": [{**h, "text": h["text"][:400]} for h in found]}))
        elif t == "knowledge_exclude":           # take a file out (or put it back)
            ex = list(self.cfg.get("knowledge", {}).get("excluded", []))
            path = m.get("path", "")
            ex = [x for x in ex if x.lower() != path.lower()] + ([path] if m.get("on") else [])
            self.cfg = cfgmod.update(self.cfg, {"knowledge": {"excluded": ex}})
            if m.get("on"):
                kn._drop(path.lower())
            await self.send({"type": "config", "config": self.cfg})
            kn.rescan()
            await ws.send(json.dumps(await run(kn.list_files, m.get("text", ""), m.get("filter", "all"))))
        elif t == "knowledge_open":              # a file of the list, opened with its program
            from .tools.files import RUNS
            path = m.get("path", "")
            if path.lower() in {p.lower() for p in kn.files} and os.path.splitext(path)[1].lower() not in RUNS:
                os.startfile(path)

    # ---------- Ajustes › Herramientas: her own (JSON), MCP servers, secrets ----------
    async def _tools_message(self, ws, m: dict):
        from . import vault
        from .tools import custom as custom_mod
        from .tools.mcp import claude_desktop_servers
        t = m["type"]
        reply = lambda msg: ws.send(json.dumps(msg))
        if t == "custom_list":
            self.custom.refresh(force=True)
        elif t == "custom_open":               # the folder (or one file) in the PC's own explorer/editor
            path = custom_mod.FOLDER / m["file"] if m.get("file") else custom_mod.FOLDER
            custom_mod.FOLDER.mkdir(parents=True, exist_ok=True)
            if path.resolve().is_relative_to(custom_mod.FOLDER.resolve()) and path.exists():
                os.startfile(path)
        elif t == "custom_new":                # an example file to start from, opened to edit
            custom_mod.FOLDER.mkdir(parents=True, exist_ok=True)
            n, path = 1, custom_mod.FOLDER / "mi_herramienta.json"
            while path.exists():
                n += 1; path = custom_mod.FOLDER / f"mi_herramienta_{n}.json"
            ex = dict(custom_mod.EXAMPLE, name=f"mi_herramienta{'' if n == 1 else '_' + str(n)}")
            path.write_text(json.dumps(ex, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.startfile(path)
            self.custom.refresh(force=True)
        if t.startswith("custom_"):
            await reply({"type": "custom_tools", "files": self.custom.files, "folder": str(custom_mod.FOLDER)})
            return
        if t == "mcp_list":
            pass
        elif t == "mcp_refresh":
            self.mcp.sync(relist=True)
        elif t == "mcp_import":                # Claude Desktop's servers (or mcpo's), those not here yet
            have = {s["name"] for s in self.cfg["mcp"]["servers"]}
            new = [s for s in claude_desktop_servers() if s["name"] not in have]
            if new:
                self.cfg = cfgmod.update(self.cfg, {"mcp": {"servers": self.cfg["mcp"]["servers"] + new}})
                await self.send({"type": "config", "config": self.cfg})
                self.mcp.sync()
            await reply({"type": "mcp_imported", "count": len(new)})
        if t.startswith("mcp_"):
            await reply({"type": "mcp", "servers": self.mcp.info()})
            return
        if t == "secret_set" and m.get("name") and m.get("value"):
            vault.put(re.sub(r"[^\w.\-]", "_", m["name"].strip())[:60], m["value"])
        elif t == "secret_remove" and m.get("name") and m["name"] != "kdesktop.token":
            vault.remove(m["name"])
        await reply({"type": "secrets", "names": vault.names()})

    # ---------- the reading sheet (a long answer, code, a list: shown whole on the screens) ----------
    async def show_sheet(self, text: str, asked: str = ""):
        self.sheet = {"type": "sheet", "text": text, "asked": asked, "t": time.time()}
        LOG.info("sheet: %d characters", len(text))
        await self.send(self.sheet)

    # ---------- talking from a screen (the talk button: a phone, a browser) ----------
    async def _talk_start(self, ws):
        """The button is down: she stops if she was talking, listens, answers on that screen, and her model and voice
        start loading while you speak."""
        if self.state in ("speaking", "thinking"):
            await self.interrupt()
        await self.set_attention(0)
        await self.voice_to(ws)                 # you talk to her here: she answers here
        self.screen_talk = True
        await self.set_state("listening")
        if self.brain:
            asyncio.create_task(self._wake_brain())

    async def _talk_audio(self, m: dict, ws=None):
        """What you said with the button, whole: no name needed (you pressed it), and no echo checks (the browser
        cancels its own echo, and the PC's sound doesn't reach a phone's mic)."""
        try:
            raw = base64.b64decode(m.get("pcm16") or "")
            pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        except Exception:
            pcm = np.zeros(0, np.float32)
        sr = int(m.get("sample_rate") or 16000)
        if sr != 16000 and len(pcm):
            pcm = np.interp(np.arange(0, len(pcm), sr / 16000), np.arange(len(pcm)), pcm).astype(np.float32)
        self.screen_convo = bool(m.get("convo"))  # a tap: after answering she keeps listening there; held down: not
        if m.get("continuous"):
            # always listening on a screen: decided as the PC's mic (her name, or just after she answered)
            await self._segment(pcm if len(pcm) else None, None, {"from": "screen"}, screen=ws)
            return
        self.screen_talk = False
        t0 = time.perf_counter()
        text = await self._transcribe(pcm)
        stt_ms = round(1000 * (time.perf_counter() - t0))
        LOG.info("heard from a screen %r (%.1f s, stt %d ms)", text, len(pcm) / 16000, stt_ms)
        if not text or not re.search(r"\w", text):
            if self.state == "listening":
                await self.set_state("idle")
            return
        if is_stop(text):
            await self.interrupt()
            await self.set_state("idle")
            return
        LOG.info("user: %r (stt %d ms, from a screen)", text, stt_ms)
        await self.send({"type": "user_text", "text": text, "stt_ms": stt_ms})
        await self.start_turn(text, t_user_end=t0, stt_ms=stt_ms, source="screen")

    def _decide(self, text, played, sim, yes, rest, busy, name_on_pc, info) -> tuple[str, str]:
        """What to do with a stretch you said, and the text to use (only your words, when mixed with the PC's)."""
        if not text or not re.search(r"\w", text):
            return "empty", text
        if busy and not self._is_user(text):
            return "her own words", text
        named = yes and not name_on_pc            # her name, and not because the PC said it
        if sim >= self.cfg["mic"].get("echo_text_sim", 0.6) and not named:
            # waiting for you (just called, or right after answering): your words mixed with a video's still count
            mine = own_words(text, played)
            if not busy and self.attentive() and self.mode != "open" and len(mine.split()) >= 2 and info.get("person", 0) >= 0.3:
                return ("stop" if is_stop(mine) else "turn"), mine
            return "the PC", text
        ending = is_end(rest if (yes and rest) else text)
        if ending and (self.attentive() or busy or yes):
            return ("end" if ending == "quiet" else "bye"), text
        if self.mode == "open":
            if busy and self.cfg["mic"].get("barge_in", "name") == "off":
                return "busy", text
            return ("stop" if is_stop(text) else "turn"), text
        if named:
            if not rest:
                return "called", text
            return ("stop" if is_stop(rest) else "turn"), text
        if busy and cuts_her(text):
            return "stop", text
        if (busy and info.get("from") != "screen" and self.listener and self.listener.system_aec
                and self.cfg["mic"].get("barge_in", "name") in ("smart", "always")):
            words = re.findall(r"\w+", text.lower())
            if len(words) >= 2 and not all(w in BACKCHANNEL for w in words):
                return "turn", text          # «Hablándole»: talking over her on the PC's mic is for her
        # (a phone's mic has no Windows canceller behind it: her voice from its speaker, or people in the room, would
        #  cut her off; there only her name or «para» do)
        if busy or not self.attentive():
            return "not for her", text
        return ("stop" if is_stop(text) else "turn"), text

    # ---------- turns ----------
    async def interrupt(self):
        if self.turn and not self.turn.done():
            self.turn.cancel()
        if self.pending or self.state == "speaking":
            await self.send({"type": "stop"})
        if self.spoken and self.brain:
            self.brain.finish(self.turn_said, " ".join(self.spoken), complete=False)
            self.spoken = []
        self.pending.clear()
        self.unplayed.clear()
        self.current_text = ""

    async def start_turn(self, text: str, t_user_end: float | None = None, stt_ms: int = 0, source: str = "voice",
                         event: str | None = None):
        await self.interrupt()
        if self.brain:
            self.brain.busy()                   # no memory learning while she answers
        self.turn_t, self.turn_heard, self.turn_source = time.perf_counter(), False, source
        self.turn_id += 1
        self.turn = asyncio.create_task(self._respond(text, self.turn_id, t_user_end or time.perf_counter(), stt_ms, event))

    async def _respond(self, text: str, tid: int, t0: float, stt_ms: int, event: str | None = None):
        from .turn import Turn
        lat = {"stt_ms": stt_ms}
        await self.set_state("thinking")
        self.turn_said = text
        if self.gpu and (why := await self.gpu.take()):   # a game or GPU Swap's pause: no GPU, she says so
            await self.set_state("idle")
            if self.brain:
                self.brain.resume()
            await self.gpu_blocked(why)
            return
        self.load_voice()
        if await self.brain.llm.loaded() is False:
            # her model isn't loaded (Echo starts without it, and closing frees it): it starts loading now and she
            # says so at once, made ahead, instead of a silent wait of several seconds
            await self.send({"type": "note", "key": "waking"})
            if not getattr(self, "waking", False):
                asyncio.create_task(self._wake_brain())
            if event is None:                   # a timer going off: no «I'm waking up» before it
                options = WAKING.get(self.spoken_lang(), WAKING["en"])
                self.waking_n = getattr(self, "waking_n", -1) + 1
                await self._say_now("calm", options[self.waking_n % len(options)])
        try:
            await Turn(self, text, tid, t0, lat, self.turn_source, event).run()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            LOG.exception("turn failed")
            await self.send({"type": "error", "text": str(e)})
            await self.set_state("idle")

    def _take_tags(self, s: str, emotion: str):
        tags = TAG_RE.findall(s)
        for t in tags:
            if t.lower() in TAGS:
                emotion = t.lower()
        return emotion, clean_text(TAG_RE.sub("", s))

    async def _speak_worker(self, q: asyncio.Queue, tid: int, t0: float, lat: dict, keep_attention: bool = False):
        loop = asyncio.get_running_loop()
        from .voice import STYLE_FOR_EMOTION, pause_after
        while True:
            item = await q.get()
            if item is None:
                break
            emotion, sent = item
            u = await loop.run_in_executor(self.tts_pool, lambda: self._utterance(sent, STYLE_FOR_EMOTION.get(emotion, "cheerful")))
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
            msg = {"type": "utterance", "id": uid, "turn": tid, "emotion": emotion, "text": shown(sent),
                   "sample_rate": u.sample_rate, "visemes": u.visemes, "pcm16": base64.b64encode(pcm16).decode(),
                   "pause_ms": pause_after(sent)}
            self.unplayed[uid] = msg
            await self.send(msg)
        # wait until everything sent has been played
        while self.pending and tid == self.turn_id:
            await asyncio.sleep(0.05)
        if tid == self.turn_id:
            await self.set_state("idle")
            if self.brain:
                self.brain.resume()
            if self.no_follow_up:
                self.no_follow_up = False
            elif (self.mode == "hybrid" and self.turn_source == "voice") or keep_attention or (
                    self.screen_convo and self.turn_source in ("voice", "screen")):
                await self.set_attention(self.cfg["mic"].get("follow_up_s", 8))

    ACK_FILE = cfgmod.ROOT / "data" / "voice_cache.pkl"

    def _utterance(self, text: str, style: str):
        """Libra + effect; short fixed phrases (the «yes?») are kept, keyed by the voice that made them, also on disk:
        they sound at once even while Libra isn't loaded (Echo starts without it)."""
        v = self.voice
        key = (text, style, v.voice, v.language, v.pace, v.effect, v.pitch, v.formant)
        if text in self._ack_texts():
            cache = self._acks()
            if key not in cache:
                cache[key] = v.say(text, style)
                self._acks_dirty = True
            return cache[key]
        return v.say(text, style)

    def _acks(self) -> dict:
        if not hasattr(self, "_ack_cache"):
            import pickle
            try:
                self._ack_cache = pickle.loads(self.ACK_FILE.read_bytes())
            except Exception:
                self._ack_cache = {}
        return self._ack_cache

    def _save_acks(self):
        if getattr(self, "_acks_dirty", False):
            import pickle
            self.ACK_FILE.parent.mkdir(exist_ok=True)
            tmp = self.ACK_FILE.with_suffix(".tmp")
            tmp.write_bytes(pickle.dumps(self._ack_cache))
            tmp.replace(self.ACK_FILE)
            self._acks_dirty = False

    @staticmethod
    def _ack_texts() -> set:
        return {t for d in (ACKS, PREFACES, WAKING) for opts in d.values() for t in opts}

    def spoken_lang(self) -> str:
        """The language she speaks: her voice's (Ajustes › Voz)."""
        return self.cfg["voice"].get("language", "en")

    def preface(self) -> str:
        lang = self.spoken_lang()
        options = PREFACES.get(lang, PREFACES["en"])
        self.preface_n = getattr(self, "preface_n", -1) + 1
        return options[self.preface_n % len(options)]

    def _prepare_acks(self):
        """Makes the «yes?» of the current voice ahead (on the TTS thread, while nobody is waiting)."""
        lang = self.spoken_lang()
        for text in ACKS.get(lang, ACKS["en"]):
            self._utterance(text, "cheerful")
        for text in PREFACES.get(lang, PREFACES["en"]) + WAKING.get(lang, WAKING["en"]):
            self._utterance(text, "calm")
        self._save_acks()
        if not self._talking():                  # loaded only to make them (first start, another voice): free it again
            self.voice.unload()

    def _talking(self) -> bool:
        """She is in a conversation: talked to less than llm.keep_minutes ago, or busy now."""
        minutes = self.cfg["llm"].get("keep_minutes", 30)
        last = max(self.turn_t or 0.0, getattr(self, "last_busy", 0.0))
        recent = bool(last) and time.perf_counter() - last < minutes * 60
        return recent or self.state != "idle" or self.user_speaking

    def load_voice(self):
        """Libra starts loading (on the TTS thread, so what she says next waits for it, in order)."""
        if self.voice:                           # even if it was: K-Lab may have freed it meanwhile
            asyncio.get_running_loop().run_in_executor(self.tts_pool, self.voice.load)

    # ---------- screens: which one speaks ----------
    def voice_screen(self):
        """The screen that plays her voice: the one that asked for it, else the app's window, else the first browser."""
        if self.voice_claim in self.screens:
            return self.voice_claim
        for ws, kind in self.screens.items():
            if kind == "app":
                return ws
        return next(iter(self.screens), None)

    async def set_pc_mute(self, on: bool, save: bool = True):
        """The PC's mic on or off (kept in the config: still muted after a restart)."""
        if self.listener:
            self.listener.muted = on
        if save and on != bool(self.cfg["mic"].get("muted")):
            self.cfg = cfgmod.update(self.cfg, {"mic": {"muted": on}})
            await self.send({"type": "config", "config": self.cfg})
        await self.send({"type": "muted", "value": on})

    async def voice_to(self, ws):
        """Her voice goes where you talk to her: the screen you wrote or spoke on (a phone, a browser), or, for the PC's
        mic, back to the app's window (None)."""
        claim = ws if ws in self.screens else None
        if claim is not self.voice_claim:
            self.voice_claim = claim
            await self.announce_screens()

    async def announce_screens(self):
        voice = self.voice_screen()
        for ws in list(self.screens):
            try:
                await ws.send(json.dumps({"type": "voice_here", "value": ws is voice, "screens": len(self.screens)}))
            except Exception:
                pass

    def web_info(self) -> dict:
        from .web import lan_address
        ip = lan_address() if self.cfg["web"].get("lan") else None
        return {"type": "web_info", "local": f"http://localhost:{PORT}/", "port": PORT,
                "lan": f"http://{ip}:{PORT}/" if ip else None}

    # ---------- app messages ----------
    async def handle(self, ws):
        self.clients.add(ws)
        await ws.send(json.dumps({"type": "hello", "state": self.state, "since": self.state_t, "now": time.time(),
                                  "config": self.cfg, "displays": self.displays}))
        if self.timers:
            await ws.send(json.dumps({"type": "timers", "items": self.timers.pending()}))
        if getattr(self, "sheet", None) and time.time() - self.sheet["t"] < 1800:     # a new screen: the last sheet too
            await ws.send(json.dumps(self.sheet))
        if self.unplayed:          # a new window while she talks: go on from the sentence she was saying
            LOG.info("new window: sending again %d sentences", len(self.unplayed))
            for msg in list(self.unplayed.values()):
                await ws.send(json.dumps(msg))
        try:
            async for raw in ws:
                m = json.loads(raw)
                t = m.get("type")
                if t in ("playback_started", "playback_ended") and ws in self.screens and ws is not self.voice_screen():
                    continue                   # a silent screen (another one plays her voice)
                if t == "screen":              # a page that shows her: the app's window or a browser
                    self.screens[ws] = "app" if m.get("app") == "electron" else "browser"
                    if m.get("displays"):
                        self.displays = m["displays"]
                        await self.send({"type": "displays", "displays": self.displays})
                    await self.announce_screens()
                elif t == "free_models":       # the HUD button: her model and her voice leave the GPU now
                    asyncio.create_task(self.free_models())
                elif t == "take_voice":        # «sound here» on a screen
                    if ws in self.screens:
                        self.voice_claim = ws
                        await self.announce_screens()
                elif t == "core_autostart":    # Ajustes › General: the core on its own at sign-in (autostart.py)
                    from . import autostart
                    if "on" in m:
                        autostart.set_enabled(bool(m["on"]))
                    await ws.send(json.dumps({"type": "core_autostart", "on": autostart.enabled()}))
                elif t.startswith(("custom_", "mcp_", "secret")):
                    await self._tools_message(ws, m)
                elif t == "sheet_note":        # the sheet's «save as a note»
                    text = (getattr(self, "sheet", None) or {}).get("text", "")
                    if text:
                        result = await self.toolbox.run("add_note", {"text": text}, via="screen")
                        await ws.send(json.dumps({"type": "sheet_saved", "ok": not result.startswith("Error"), "text": result}))
                elif t == "sheet_read":        # the sheet's «read it to me»: aloud, sentence by sentence, no code
                    text = (getattr(self, "sheet", None) or {}).get("text", "")
                    if text:
                        await self._read_aloud(text)
                elif t == "sheet_close":       # closed on one screen: on all of them
                    self.sheet = None
                    await self.send({"type": "sheet_close"})
                elif t == "talk_start":        # a screen's talk button (a phone): you are talking to her there
                    await self._talk_start(ws)
                elif t == "talk_energy":       # your voice's level on that screen: every face reacts to it
                    await self.send({"type": "user_energy", "value": float(m.get("value", 0))})
                elif t == "talk_audio":        # what you said there, whole (16 kHz mono int16, base64)
                    asyncio.create_task(self._talk_audio(m, ws))
                elif t == "talk_cancel":
                    self.screen_talk = False
                    if self.state == "listening":
                        await self.set_state("idle")
                elif t == "time":              # a screen setting its clock to the core's (faces move alike everywhere)
                    await ws.send(json.dumps({"type": "time", "t0": m.get("t0"), "now": time.time()}))
                elif t == "clock":
                    LOG.info("screen clock (%s): offset %s ms, round trip %s ms", self.screens.get(ws, "?"), m.get("offset_ms"), m.get("rtt_ms"))
                elif t == "web_info":
                    await ws.send(json.dumps(self.web_info()))
                elif t.startswith("kdesktop_") and self.kdesktop:     # Ajustes › Conexiones
                    if t == "kdesktop_pair":
                        problem = await self.kdesktop.pair(m.get("code", ""))
                        await ws.send(json.dumps({"type": "kdesktop_paired", "error": problem}))
                    elif t == "kdesktop_unpair":
                        await self.kdesktop.unpair()
                    elif t == "kdesktop_refresh":
                        await self.kdesktop.refresh()
                    await self.kdesktop.announce()
                elif t == "playback_started":
                    self.utt_started = time.perf_counter()
                    self.turn_heard = True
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
                    LOG.info("user (typed): %r", m["text"])
                    if ws in self.screens:
                        await self.voice_to(ws)      # written on a screen: she answers there
                    await self.set_attention(0)
                    await self.send({"type": "user_text", "text": m["text"]})
                    await self.start_turn(m["text"], source="text")
                elif t == "shutdown":          # the app is closing: put the volumes back, then go
                    LOG.info("shutdown requested")
                    await self.shutdown()
                elif t == "interrupt":
                    await self.interrupt(); await self.set_state("idle")
                elif t == "mute":              # kept in the config: still muted after a restart
                    await self.set_pc_mute(bool(m.get("on")), m.get("save", True))
                elif t == "get_config":
                    await ws.send(json.dumps({"type": "config", "config": self.cfg}))
                elif t == "set_config":
                    old_dev = (self.cfg["mic"].get("device"), self.cfg["mic"].get("capture"))
                    old_web = dict(self.cfg["web"])
                    old_kd = dict(self.cfg["kdesktop"])
                    old_mcp = json.dumps(self.cfg.get("mcp"), sort_keys=True)
                    old_docs = json.dumps(self.cfg.get("knowledge", {}), sort_keys=True)
                    self.cfg = cfgmod.update(self.cfg, m.get("patch", {}))
                    if self.listener:
                        self.listener.cfg = self.cfg["mic"]
                        self.listener.muted = bool(self.cfg["mic"].get("muted"))
                        if (self.cfg["mic"].get("device"), self.cfg["mic"].get("capture")) != old_dev:     # another mic or canceller: reopen
                            self.listener.stop()
                            from .listen import Listener
                            self.listener = Listener(self.cfg["mic"], self._on_start, self._on_energy, self._on_end, echo=self.echo)
                            self.listener.start()
                    if self.voice:
                        self.voice.configure(self.cfg["voice"])
                        asyncio.get_running_loop().run_in_executor(self.tts_pool, self._prepare_acks)
                    await self.send({"type": "config", "config": self.cfg})
                    if self.mcp and json.dumps(self.cfg.get("mcp"), sort_keys=True) != old_mcp:     # servers added, changed, off
                        self.mcp.sync()
                        await ws.send(json.dumps({"type": "mcp", "servers": self.mcp.info()}))
                    if self.knowledge and json.dumps(self.cfg.get("knowledge", {}), sort_keys=True) != old_docs:
                        self.knowledge.rescan()            # folders, files taken out, OCR, speed, paused: it looks again
                        await self.send(self.knowledge.info())
                    if self.cfg["kdesktop"] != old_kd and self.kdesktop:     # another address, off, hidden ones: read again
                        self.kdesktop.start(again=True)
                    if self.cfg["web"] != old_web:
                        await self.send(self.web_info())
                        wide = lambda w: bool(w.get("lan") or w.get("proxy"))
                        if wide(self.cfg["web"]) != wide(old_web):
                            asyncio.create_task(self.serve())     # another address to listen on: the connections start again
                elif t == "clear_history":
                    self.brain.forget_conversation()
                elif t.startswith("memory_"):
                    await self._memory_message(ws, m)
                elif t == "end_conversation":     # the ✕ next to «listening to you»: done, back to «say Echo»
                    await self.set_attention(0)
                    if self.state == "listening" and not self.user_speaking:
                        await self.set_state("idle")
                elif t == "listen_now":            # the hotkey: listen to me now, no name needed
                    if self.state in ("speaking", "thinking"):
                        await self.interrupt()
                    secs = self.cfg["mic"].get("follow_up_s", 8) + 4
                    await self.set_state("listening")
                    await self.set_attention(secs)
                    self.turn_source = "voice"
                    asyncio.create_task(self._idle_if_silent(secs))
                elif t == "confirm_answer":
                    if self.confirming and not self.confirming.done():
                        self.confirming.set_result(m.get("answer") if m.get("answer") in ("yes", "no", "always") else "no")
                elif t == "undo_last":
                    undone = await self.toolbox.undo()
                    await self.send({"type": "memories_changed"})
                    await ws.send(json.dumps({"type": "undone", "text": undone}))
                elif t.startswith("knowledge_") and self.knowledge:
                    await self._knowledge_message(ws, m)
                elif t == "tools_list":
                    await ws.send(json.dumps({"type": "tools", "items": self._tools_info()}))
                elif t == "tool_test":
                    result = await self.toolbox.run(m["name"], m.get("args", {}), via="settings")
                    await ws.send(json.dumps({"type": "tool_result", "name": m["name"], "text": result}))
                elif t == "timers_list":
                    await ws.send(json.dumps({"type": "timers", "items": self.timers.pending()}))
                elif t == "timer_cancel":
                    self.timers.remove(m.get("id", ""))
                    await self.send({"type": "timers", "items": self.timers.pending()})
                elif t.startswith("notes_"):          # Ajustes › Notas
                    if t == "notes_add" and m.get("text", "").strip():
                        self.notes.add(m["text"])
                    elif t == "notes_update":
                        self.notes.update(m["id"], m.get("text", ""))
                    elif t == "notes_delete":
                        self.notes.remove(m.get("id", ""))
                    if t == "notes_list":
                        await ws.send(json.dumps({"type": "notes", "items": self.notes.all()}))
                    else:
                        await self.send({"type": "memories_changed"})
                elif t == "activity_list":
                    from . import store
                    await ws.send(json.dumps({"type": "activity", "items": store.read_jsonl("activity.jsonl", 300)[::-1]}))
                elif t == "list_devices":
                    from .wincapture import capture_devices
                    devs = [{"index": d["id"], "name": d["name"]} for d in capture_devices()]
                    await ws.send(json.dumps({"type": "devices", "devices": devs,
                                              "system_aec": bool(self.listener and self.listener.system_aec)}))
                elif t == "list_models":
                    try:
                        ids = await self.brain.llm.models()
                    except Exception:
                        ids = []
                    await ws.send(json.dumps({"type": "models", "models": ids}))
                elif t == "voice_test":
                    lang = self.spoken_lang()
                    await self._say("happy", VOICE_SAMPLES.get(lang, VOICE_SAMPLES["en"]))
                elif t == "say":
                    await self.interrupt()
                    self.turn_id += 1
                    q: asyncio.Queue = asyncio.Queue()
                    await q.put((m.get("emotion", "happy"), m["text"])); await q.put(None)
                    self.turn = asyncio.create_task(self._speak_worker(q, self.turn_id, time.perf_counter(), {}))
        finally:
            self.clients.discard(ws)
            if self.screens.pop(ws, None):
                if self.voice_claim is ws:
                    self.voice_claim = None
                await self.announce_screens()

    async def acknowledge(self):
        """«Yes?» when you only say her name: you know she heard you. Pre-made, so it sounds at once."""
        lang = self.spoken_lang()
        options = ACKS.get(lang, ACKS["en"])
        self.ack_n = getattr(self, "ack_n", -1) + 1
        text = options[self.ack_n % len(options)]
        await self.set_attention(self.cfg["mic"].get("follow_up_s", 8) + 4)
        await self._say("happy", text, keep_attention=True)

    async def shutdown(self):
        await self.interrupt()
        if self.mcp:
            self.mcp.stop_all()
        if self.knowledge:
            self.knowledge.stop()
        if self.listener:
            self.listener.stop()
        if self.ducker:
            self.ducker.close()            # waits until the volumes are back
        if self.brain:
            self.brain.meaning.save_cache()
            if self.gpu:
                await self.gpu.release()
            if self.cfg["llm"].get("unload_on_exit", True):
                await self.free_llm()      # Echo closed: the GPU is free at once, not after Llama-Swap's 10 min
        logging.shutdown()
        os._exit(0)

    async def _idle_if_silent(self, secs: float):
        """After «listen to me now», back to rest if nothing was said."""
        await asyncio.sleep(secs + 0.5)
        if self.state == "listening" and not self.user_speaking and not self.attentive():
            await self.set_state("idle")

    async def _read_aloud(self, markdown: str):
        """A text read whole, as it is (no AI): code left out, list marks and markdown off, sentence by sentence."""
        from .turn import split_sentences
        t = re.sub(r"```.*?(```|$)", " ", markdown, flags=re.S)
        t = re.sub(r"^\s*(#+|[-*•]|\d+[.)])\s*", "", t, flags=re.M)
        t = re.sub(r"[*_`]+", "", t)
        t = re.sub(r"\s*\n\s*", ". ", t.strip())
        t = re.sub(r"([.!?])\.\s", r"\1 ", t)
        await self.interrupt()
        self.turn_source = "text"
        self.turn_id += 1
        q: asyncio.Queue = asyncio.Queue()
        for sent in split_sentences(t):
            if re.search(r"\w", sent):
                await q.put(("neutral", sent))
        await q.put(None)
        self.turn = asyncio.create_task(self._speak_worker(q, self.turn_id, time.perf_counter(), {}))

    async def _say(self, emotion: str, text: str, keep_attention: bool = False):
        """Says a text as it is (no AI): trying a voice, or «yes?» when called."""
        self.turn_source = "voice" if keep_attention else "text"
        await self.interrupt()
        self.turn_id += 1
        q: asyncio.Queue = asyncio.Queue()
        await q.put((emotion, text))
        await q.put(None)
        self.turn = asyncio.create_task(self._speak_worker(q, self.turn_id, time.perf_counter(), {}, keep_attention))

    # ---------- tools: asking first, timers going off, settings
    async def confirm(self, tool, args: dict) -> str | None:
        """Asks before a risky tool, aloud and on screen; «yes», «no», «always» (don't ask again) or None (no answer)."""
        lang = self.spoken_lang()
        what = f"{tool.title.get('es' if lang == 'es' else 'en')}: " + ", ".join(str(v) for v in args.values() if v not in ("", None, 0))
        self.confirming = asyncio.get_running_loop().create_future()
        await self.send({"type": "confirm", "text": what, "tool": tool.name})
        question = {"es": f"¿{what}? ¿Lo hago?", "en": f"{what}. Shall I do it?"}.get(lang, f"{what}. Shall I do it?")
        await self._say_now("thinking", question)
        await self.set_attention(20)
        try:
            return await asyncio.wait_for(self.confirming, 20)
        except asyncio.TimeoutError:
            return None
        finally:
            self.confirming = None
            await self.send({"type": "confirm", "text": None})

    async def _say_now(self, emotion: str, text: str):
        """A line in the middle of a turn (a question), waited for until it has been played."""
        from .voice import pause_after
        u = await asyncio.get_running_loop().run_in_executor(self.tts_pool, lambda: self._utterance(text, "calm"))
        self.utt_seq += 1
        uid = self.utt_seq
        self.pending.add(uid)
        pcm16 = (np.clip(u.pcm, -1, 1) * 32767).astype(np.int16).tobytes()
        msg = {"type": "utterance", "id": uid, "turn": self.turn_id, "emotion": emotion, "text": shown(text),
               "sample_rate": u.sample_rate, "visemes": u.visemes, "pcm16": base64.b64encode(pcm16).decode(),
               "pause_ms": pause_after(text)}
        self.unplayed[uid] = msg
        await self.send(msg)
        for _ in range(400):
            if uid not in self.pending:
                break
            await asyncio.sleep(0.05)

    def patch_config(self, patch: dict):
        self.cfg = cfgmod.update(self.cfg, patch)
        self.send_threadsafe({"type": "config", "config": self.cfg})

    async def _timer_fired(self, t: dict):
        """A timer or reminder is due: she says it in her own words (after what she is saying, if she is talking)."""
        await self.send({"type": "timers", "items": self.timers.pending()})
        await self.send({"type": "timer_fired", "timer": t})
        for _ in range(240):                       # let her finish a sentence or a turn first (at most 2 min)
            if self.state == "idle" and not self.user_speaking:
                break
            await asyncio.sleep(0.5)
        from .brain import activity
        activity("timer", "fired", text=t.get("label") or t["kind"], via="timer")
        what = f"the {t['kind']} '{t['label']}'" if t.get("label") else f"a {t['kind']} without a label"
        late = " It went off while Echo was closed, so it is late: say so." if t.get("late") else ""
        note = f"Your {t['kind']} has just gone off: {what}.{late} Tell the user right now, in one short sentence, that it's time."
        self.turn_source = "event"
        await self.start_turn("", source="event", event=note)

    def _tools_info(self) -> list[dict]:
        tc = self.cfg.get("tools", {})
        off = set(tc.get("disabled", []))
        return [{"name": t.name, "topic": t.topic, "title": t.title, "description": t.description, "examples": t.examples[:3],
                 "risk": self.toolbox.risk(t), "default_risk": t.risk, "enabled": t.name not in off, "reads_only": t.reads_only,
                 "params": t.params, "approved": t.name in tc.get("approved", [])} for t in self.toolbox.all()]

    async def _memory_message(self, ws, m: dict):
        """Ajustes › Memoria: list, add, edit, delete, clear. Every change is announced so open pages refresh."""
        from .brain import activity
        mem, t, loop = self.brain.memory, m["type"], asyncio.get_running_loop()
        if t == "memory_add" and m.get("text", "").strip():
            item, new = await loop.run_in_executor(self.cpu_pool, lambda: mem.add(m["text"], m.get("kind", "fact"), float(m.get("importance", 0.9)), "manual"))
            activity("memory", "remembered", text=item["text"], via="settings", new=new)
        elif t == "memory_update":
            item = mem.update(m["id"], text=m.get("text"), kind=m.get("kind"), importance=m.get("importance"))
            if item:
                activity("memory", "edited", text=item["text"], via="settings")
        elif t == "memory_delete":
            item = mem.remove(m["id"])
            if item:
                activity("memory", "forgot", text=item["text"], via="settings")
        elif t == "memory_clear":
            mem.clear()
            activity("memory", "forgot everything", via="settings")
        if t == "memory_list":
            await ws.send(json.dumps({"type": "memories", "items": mem.all()}))
        else:
            await self.send({"type": "memories_changed"})

    async def serve(self):
        """WebSocket and web pages on one port: this PC only, or the whole network with web.lan (web.py)."""
        from .web import process_request
        if self.server:
            self.server.close()
            await self.server.wait_closed()
        host = "0.0.0.0" if self.cfg["web"].get("lan") or self.cfg["web"].get("proxy") else HOST
        self.server = await websockets.serve(self.handle, host, PORT, max_size=32 * 1024 * 1024,
                                             process_request=process_request(self))
        LOG.info("listening on ws://%s:%d (pages on http://localhost:%d/)", host, PORT, PORT)

    async def main(self):
        self.loop = asyncio.get_running_loop()
        if "key" in self.cfg["web"]:                 # the old access key: devices of the network no longer need one
            self.cfg["web"].pop("key")
            cfgmod.save(self.cfg)
        await self.serve()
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
