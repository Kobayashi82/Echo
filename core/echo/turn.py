"""One turn of Echo's mind (docs/herramientas.md): fixed phrase → or the AI, with tools only when they are needed.

    1. A fixed phrase (quick.py) runs its tool at once; she then says it in her own words (no tools offered).
    2. Otherwise the tools whose example phrases are close to what you said are candidates (chooser.py). None → chat.
    3. With candidates, two things start together on the model's two slots: the chat answer (held back, not spoken yet)
       and a one-letter decision «does one of these fit?». No → the held chat goes on: zero extra wait. Yes → the chat is
       dropped before a word is said and a tool turn runs, with a short context and only the candidates.
    4. A tool turn: at most 3 rounds and 3 calls, then she must answer. The program runs the tools (runtime.py).
    5. Every sentence is checked before it is said: one claiming an action no tool did is not said (claims.py).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time


from . import claims, prompts, quick
from . import config as cfgmod

LOG = logging.getLogger("echo")
TAG_RE = re.compile(r"\[(\w+)\]")
END_RE = re.compile(r"([.!?…]+[\"')\]]*)(\s+)")       # never at the end of the buffer: «2.» may be «2.54»
SOFT_RE = re.compile(r"([,;:—])\s+")
EMOTIONS = ["neutral", "happy", "excited", "sad", "angry", "surprised", "thinking", "doubtful", "teasing", "tender"]
MAX_ROUNDS, MAX_CALLS = 3, 6       # «abre Steam, Discord, el bloc de notas y…»: several calls in one order
PREFACE_AFTER = 1.5                 # a tool turn with nothing said yet by then: «un momento…»
TOOL_HISTORY = 6        # messages of history a tool turn sees (short: fast to read)




class Turn:
    def __init__(self, core, text: str, tid: int, t0: float, lat: dict, source: str = "voice", event: str | None = None):
        self.core, self.text, self.tid, self.t0, self.lat = core, text, tid, t0, lat
        self.source, self.event = source, event
        self.brain, self.box = core.brain, core.toolbox
        self.q: asyncio.Queue = asyncio.Queue()
        self.reply: list[str] = []
        self.written: list[str] = []    # the model's whole answer as written (code and lists included): the sheet
        self.emotion = "neutral"
        self.dropped = False            # a sentence claiming an undone action was not said
        self.fallback_tools = None      # a chat turn that had tool candidates: if she claims an action, they are used
        self.to_tools = None
        self.acted = False              # a tool ran in this turn (its answer ends without an empty question)
        self.derailed = False           # the model started thinking aloud: the rest of that answer is not said
        self.repeated = False           # …or started repeating its previous answer
        self.wrong_language = False     # …or started in a language that isn't her voice's
        self.lang_ok = False            # a sentence in her language has been said already
        self.question: tuple | None = None

    @property
    def lang(self) -> str:
        return self.core.cfg["voice"].get("language", "en")

    # ================================================================== the turn
    async def run(self):
        core = self.core
        self.box.start_turn()
        speaker = asyncio.create_task(core._speak_worker(self.q, self.tid, self.t0, self.lat))
        try:
            if self.event:
                msgs = await self.brain.prepare(None, note=self.event)
                await self._chat(msgs)
            else:
                handled, note = await self._quick()
                if handled == "silent":
                    await self.q.put(None)
                    await speaker
                    return
                if handled == "repeat":
                    await self._repeat()
                else:
                    msgs = await self.brain.prepare(self.text, note=note)
                    self.acted = handled == "tool"
                    if handled == "again":
                        await self._chat_or_tools(msgs)    # «piénsalo bien», «está mal»: the last question once more
                    elif handled:
                        await self._chat(msgs)             # the tool already ran: she just says it
                    else:
                        await self._chat_or_tools(msgs)
            if self.question is not None:
                LOG.info("reply: question at the end dropped: %r", self.question[1])
                self.question = None
            if not self.reply and self.acted:
                emo, line = self._tags(NOTHING.get(self.lang, NOTHING["en"]), "doubtful")
                await self._say_now(emo, line)
            if self.dropped:
                emo, honest = self._tags(claims.HONEST.get(self.lang, claims.HONEST["en"]), "doubtful")
                await self._say_now(emo, honest)
            await self._sheet()                 # written whole: on the screens now, while she is still saying it
            await self.q.put(None)
            await speaker
            core.spoken = []
            if self.reply and handled_ok(self):
                self.brain.finish(self.text or "", claims.for_history(self.reply, self.lang), event=bool(self.event))
            LOG.info("reply: %s", " ".join(self.reply))
            LOG.info("latency %s", self.lat)
            await core.send({"type": "latency", **self.lat})
        except asyncio.CancelledError:
            speaker.cancel()
            raise
        except Exception:
            speaker.cancel()
            raise
        finally:
            self.box.end_turn()

    # ================================================================== 1. fixed phrases
    async def _quick(self) -> tuple[str | None, str | None]:
        """(how it was handled, note for her) — handled: None (to the AI), "tool", "repeat", "silent"."""
        q = quick.match(self.text, [self.core.cfg["avatar"]["name"]])
        if q is None:
            return None, None
        LOG.info("fixed phrase: %s", q)
        run = self.box.run
        r = None
        if q.kind == "time":
            return "tool", "[The user asks the date or time: tell it, briefly.]"
        if q.kind == "timer":
            r = await run("set_timer", {"seconds": q.seconds, "label": q.text or ""}, via="rule")
        elif q.kind == "cancelTimer":
            r = await run("cancel_timer", {"which": q.text or ""}, via="rule")
        elif q.kind == "note":
            r = await run("add_note", {"text": q.text}, via="rule")
        elif q.kind == "undo":
            undone = await self.box.undo()
            return "tool", f"[Done by your program: {undone} Confirm it briefly.]" if undone else \
                "[The user asked to undo, but there is nothing recent to undo. Say so briefly.]"
        elif q.kind == "repeat":
            return "repeat", None
        elif q.kind in ("thinkAgain", "wrong"):
            # the same question again: «piénsalo bien» with the model's reasoning on; «está mal» admitting it, with
            # the tools of the question (a wrong weather wants the weather again)
            prev = next((m["content"] for m in reversed(self.brain.history) if m["role"] == "user"), "")
            if not prev:
                return None, None
            self.tool_text = prev
            t = prompts.texts(self.lang)
            if q.kind == "thinkAgain":
                self.reasoning = True
                return "again", prompts.THINK_AGAIN[t].format(q=prev)
            return "again", prompts.WRONG_ANSWER[t].format(q=prev)
        elif q.kind == "cancel":
            return "silent", None
        elif q.kind == "whatsPlaying":
            r = await run("now_playing", {}, via="rule")
        elif q.kind == "playMusic":                # her usual player (or the one named): opened if needed, then playing
            player = q.text or self.core.cfg.get("tools", {}).get("last_player", "")
            r = await run("media_control", {"action": "play", "player": player}, via="rule")
        elif q.kind.startswith("weather"):
            day = {"weather": "today", "weatherTomorrow": "tomorrow", "weatherWeek": "week"}[q.kind]
            r = await run("weather", {"place": q.text or "", "day": day}, via="rule")
        elif q.kind in ("openApp", "openWeb"):
            r = await run("open_app", {"name": q.text}, via="rule")
            if r.startswith("Error"):
                r = await run("open_website", {"site": q.text}, via="rule")
        if r is None:
            return None, None
        return "tool", f"[Your program just did this for the user: {r} Tell the user in a short sentence, in your own words.]"

    async def _repeat(self):
        last = next((m["content"] for m in reversed(self.brain.history) if m["role"] == "assistant"), "")
        for sent in split_sentences(last):
            emo, s = self._tags(sent, self.emotion)
            if s:
                await self.q.put((emo, s))
        self.reply = []

    # ================================================================== 2-3. chat, or tools
    async def _chat_or_tools(self, msgs: list[dict]):
        loop = asyncio.get_running_loop()
        candidates = await loop.run_in_executor(self.core.cpu_pool, self.box.choose, getattr(self, "tool_text", None) or self.text)
        if not candidates:
            await self._chat(msgs)
            return
        # Is a tool wanted? Beyond doubt by meaning (its example almost said): yes, no question. Otherwise the model
        # answers one letter (~0.5 s alone; run alongside the chat it slowed both down on the one GPU).
        if self.box.chooser.clear():
            letter = "A"
            LOG.info("tools: beyond doubt -> %s", candidates[0].name)
        else:
            letter = None
            try:
                letter = await self._decide(candidates)
            except Exception as e:
                LOG.warning("tools: decision failed (%s): chat", e)
            LOG.info("tools: decision %s -> %s", letter, "chat" if letter in (None, "Z") else candidates["ABCDEFGH".index(letter)].name)
        if letter in (None, "Z"):
            # a chat; but if she then says she did something («I've paused it»), the decision was wrong: tools after all
            self.fallback_tools = candidates
            await self._chat(msgs)
            return
        # the chosen one first, then the other candidates (several things in one order)
        i = "ABCDEFGH".index(letter)
        order = [candidates[i]] + [t for k, t in enumerate(candidates) if k != i]
        await self._tools(order, likely=order[0])

    async def _decide(self, candidates) -> str | None:
        letters = "ABCDEFGH"[:len(candidates)] + "Z"
        last = next((m["content"] for m in reversed(self.brain.history[:-1]) if m["role"] == "assistant"), "")
        options = "\n".join(f"{letters[i]}) {t.name}: {t.description}" for i, t in enumerate(candidates))
        prompt = [{"role": "system", "content": "You route the requests of a voice assistant to its tools. Answer with one letter."},
                  {"role": "user", "content": (f"Its last answer: «{last[-300:]}»\n" if last else "") +
                   f"The user now says: «{self.text}»\n\nWhich of these does the user want now?\n{options}\n"
                   f"Z) none: small talk, an opinion, a story, a joke, or general knowledge that never changes\n"
                   f"The weather, the time or date (here or elsewhere), news, prices, anything recent, and anything about the "
                   f"user's PC, programs, sound, timers, reminders, notes or memory always need a tool, and so does "
                   f"reading or looking something up (a poem, a page, a text): never Z for those.\nLetter:"}]
        t = time.perf_counter()
        letter = await self.brain.llm.choose(prompt, letters)
        self.lat["decide_ms"] = round(1000 * (time.perf_counter() - t))
        return letter

    async def _tools(self, at_hand, likely=None):
        """The tool turn: short context, only the tools at hand, at most MAX_ROUNDS rounds and MAX_CALLS calls.
        likely: the tool picked for this order, named to the model after the user's words."""
        system = cfgmod.tool_prompt(self.core.cfg)
        full = self.brain.prepare_messages(self.text, keep=TOOL_HISTORY)
        msgs = [{"role": "system", "content": system}] + full[1:]
        if likely is not None and msgs[-1]["role"] == "user":
            msgs[-1] = {**msgs[-1], "content": msgs[-1]["content"] + prompts.LIKELY[prompts.texts(self.lang)].format(name=likely.name)}
        self.acted = True
        preface = asyncio.create_task(self._preface())
        try:
            await self._tool_rounds(msgs, at_hand)
        finally:
            preface.cancel()

    async def _preface(self):
        """Nothing said yet after a moment: a short «un momento…» (made ahead, so it sounds at once)."""
        await asyncio.sleep(PREFACE_AFTER)
        if not self.reply and self.q.empty():
            await self.q.put(("thinking", self.core.preface()))

    async def _tool_rounds(self, msgs, at_hand):
        calls = 0
        for rnd in range(MAX_ROUNDS + 1):
            schemas = self.box.schemas(at_hand) if rnd < MAX_ROUNDS and calls < MAX_CALLS else None
            if rnd == 0 and schemas is not None:
                text, tool_calls = await self._first_round(msgs, schemas, at_hand[0])
                if tool_calls is None:
                    return
            else:
                text, tool_calls = await self._stream(msgs, schemas, self._say, max_tokens=ANSWER_TOKENS)
            if self.derailed:
                await self._answer_plainly(msgs)
                return
            if not tool_calls:
                return
            msgs.append({"role": "assistant", "content": text or "",
                         "tool_calls": [{"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
                                        for c in tool_calls]})
            for c in tool_calls:
                if c["name"] == "find_tools":
                    try:
                        query = json.loads(c["arguments"] or "{}").get("query", "")
                    except ValueError:
                        query = ""
                    found = await asyncio.get_running_loop().run_in_executor(self.core.cpu_pool, self.box.find, query, at_hand)
                    at_hand = at_hand + found
                    result = ("Now available: " + ", ".join(t.name for t in found)) if found else "No tool does that: say so plainly."
                elif calls >= MAX_CALLS:
                    result = "Not done: too many actions in one order. Tell the user what was done and what wasn't."
                else:
                    calls += 1
                    result = await self.box.run(c["name"], c["arguments"])
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": result})

    async def _first_round(self, msgs, schemas, chosen) -> tuple[str, list | None]:
        """The round that must call a tool. What the model writes in it is not said as it comes: Bonsai sometimes
        writes «I've sent play to AIMP» instead of calling (even with tool_choice=required), and that must never be
        heard. No call: once more with only the chosen tool; still none: what it wrote goes through the usual checks
        (claims, thinking aloud), and the request is kept in data/tool_text.jsonl to study. (None, None): the turn is over."""
        held: list = []

        async def hold(emo, sent):
            held.append((emo, sent))
        text, calls = await self._stream(msgs, schemas, hold, required=True, max_tokens=FIRST_ROUND_TOKENS)
        if calls:
            return text, calls
        LOG.warning("tools: wrote instead of calling a tool: %r", text[:200])
        self._keep_failed(msgs, schemas, text)
        again: list = []

        async def hold_again(emo, sent):
            again.append((emo, sent))
        text, calls = await self._stream(msgs, [chosen.schema()], hold_again, required=True, max_tokens=FIRST_ROUND_TOKENS)
        if calls:
            LOG.info("tools: called on the second try: %s", [c["name"] for c in calls])
            return text, calls
        LOG.warning("tools: no call on the second try either: %r", text[:200])
        # what it wrote instead is not a real answer, and pushed to call a tool it may ramble on to the token limit
        # (300 tokens of «Let me know! I'm here to help!» were read aloud): only its first two sentences
        for emo, sent in held[:2]:
            await self._say(emo, sent)
        if self.derailed:
            await self._answer_plainly(msgs)
        return "", None

    @staticmethod
    def _keep_failed(msgs, schemas, text):
        """The last few tool turns where the model wrote instead of calling, for finding out why."""
        from . import store
        try:
            store.append_jsonl("tool_text.jsonl", {"t": store.now(), "messages": msgs, "tools": [s["function"]["name"] for s in schemas], "text": text})
        except Exception as e:
            LOG.warning("tools: couldn't keep the failed request: %s", e)

    def _wrong_language(self, sent: str) -> bool:
        """Her first sentence is clearly in the other of Spanish/English (the conversation dragged the model along)."""
        if self.lang not in ("es", "en") or self.event:
            return False
        from .voice import written_in
        got = written_in(sent, "?")
        if got == self.lang:
            self.lang_ok = True                 # its language is clear and right: no need to look any more
        return got in ("es", "en") and got != self.lang

    def _repeats(self, sent: str) -> bool:
        """The first sentence is the same as the first of her last answer (the model looping on its own words)."""
        from .memory import plain
        last = next((m["content"] for m in reversed(self.brain.history[:-1]) if m["role"] == "assistant"), "")
        first = split_sentences(TAG_RE.sub("", last))[:1]
        norm = lambda x: re.sub(r"\W+", " ", plain(x)).strip()
        return bool(first) and len(norm(sent)) > 12 and norm(first[0]) == norm(sent)

    def _said_already(self, sent: str) -> bool:
        """This sentence (or one that only differs in punctuation) is already in this answer: the model is looping."""
        from .memory import plain
        norm = lambda x: re.sub(r"\W+", " ", plain(TAG_RE.sub("", x))).strip()
        n = norm(sent)
        return len(n) > 3 and any(norm(r) == n for r in self.reply)

    async def _answer_plainly(self, msgs):
        """The model derailed (reasoning aloud, or repeating itself): one more try, no tools, a firm short instruction.
        Derailing again: nothing more."""
        said_before = bool(self.reply)
        self.derailed = False
        t = prompts.texts(self.lang)
        note = prompts.WRONG_LANGUAGE[t] if self.wrong_language else prompts.AGAIN[t] if self.repeated else prompts.ANSWER_NOW[t]
        self.repeated = self.wrong_language = False
        retry = msgs + [{"role": "user", "content": note}]
        await self._stream(retry, None, self._say, max_tokens=120)
        if self.derailed:
            LOG.info("reply: derailed twice: stopped")
        elif not said_before and not self.reply:
            LOG.info("reply: nothing usable after derailing")

    # ================================================================== streaming → sentences → voice
    async def _stream(self, msgs, tools, say, required: bool = False, max_tokens: int | None = None) -> tuple[str, list | None]:
        """Streams the model; complete sentences go to `say` as they come. Tool calls written as text are understood."""
        buf, whole, first, calls = "", "", True, None
        held_text = False
        code = CodeFilter()
        opts = {"tool_choice": "required" if required else None}
        if max_tokens:
            opts["max_tokens"] = max_tokens
        if getattr(self, "reasoning", False):
            # «piénsalo bien»: the same model with its reasoning on (Llama-Swap's id without «:nothink»: the same
            # process, no reload); the reasoning comes apart from the answer and is never said
            opts["model"] = self.brain.llm.cfg["model"].split(":")[0]
            opts["max_tokens"] = (max_tokens or 700) + 2048
        async for ev in self.brain.llm.events(msgs, tools, **opts):
            if self.derailed:
                break                               # closing the stream stops the model too
            if "tool_calls" in ev:
                calls = ev["tool_calls"]
                continue
            piece = ev["text"]
            if "first_token_ms" not in self.lat:
                self.lat["first_token_ms"] = round(1000 * (time.perf_counter() - self.t0))
                await self.core.send({"type": "note", "key": None})
            whole += piece
            if held_text:
                continue
            buf += code.feed(piece)                 # code blocks are never read aloud
            mark = TEXT_CALL.search(buf)
            if mark or PARTIAL_CALL.search(buf):
                if mark:                            # «<tool_call><function=…»: Bonsai writing a call as text
                    held_text = True
                    buf = buf[:mark.start()]
                else:
                    continue                        # maybe the start of one: wait for more before saying it
            while True:
                m = END_RE.search(buf)
                if not m and first:
                    # the first audio out sooner: at a comma, but only with a good stretch before it (the emotion tag
                    # doesn't count): short pieces sound chopped
                    tag = TAG_RE.match(buf.lstrip())
                    start = (len(buf) - len(buf.lstrip())) + (tag.end() if tag else 0)
                    if len(buf) - start > 60:
                        m = SOFT_RE.search(buf, start + 35)
                if not m and len(buf) > LONG_PIECE:
                    # no full stop for a long stretch (a list, code without fences): cut at a comma, else a space
                    m = SOFT_RE.search(buf, LONG_PIECE // 3) or re.compile(r"\s+").search(buf, LONG_PIECE - 40)
                if not m:
                    break
                sent, buf = buf[: m.end()].strip(), buf[m.end():]
                emo, sent = self._tags(sent, self.emotion)
                if sent:
                    await say(emo, sent)
                    first = False
        if code.skipped:
            LOG.info("reply: %d characters of code not read aloud", code.skipped)
        if say == self._say and not self.derailed:
            self.written.append(whole)
        if held_text:
            text_calls = parse_text_calls(whole)
            LOG.info("tools: calls written as text: %s", text_calls)
            if tools:
                calls = (calls or []) + text_calls
        emo, rest = self._tags(buf, self.emotion)
        if rest.strip():
            await say(emo, rest.strip())
        return whole, calls

    async def _sheet(self):
        """A long answer, or one with code or a block of text, is shown whole on a sheet on the screens (what she
        says is only its spoken part)."""
        text = sheet_text(" ".join(self.written))
        spoken = len(" ".join(TAG_RE.sub("", r) for r in self.reply))
        if "```" in text or len(text) > 900 and spoken > 700:
            await self.core.show_sheet(text, self.text or "")

    def _tags(self, s: str, emotion: str) -> tuple[str, str]:
        """The sentence's emotion (its tag, else the one before) as the words confirm it (emotion.py), and its text."""
        from .emotion import refine
        from .server import clean_text
        tagged = False
        for t in TAG_RE.findall(s):
            if t.lower() in EMOTIONS:
                emotion, tagged = t.lower(), True
        self.emotion = emotion
        text = clean_text(TAG_RE.sub("", s))
        face = refine(emotion, text, tagged) if text else emotion
        if face != emotion:
            LOG.info("emotion: [%s] -> [%s] for %r", emotion, face, text[:60])
        return face, text

    async def _say(self, emo: str, sent: str):
        """A sentence to her voice, unless it claims an action no tool did in this turn. After an action, a question
        is held back: said only if something follows it (an empty «¿algo más?» at the end makes her wait for nothing)."""
        if self.derailed:
            return
        if not re.search(r"\w", sent):                       # «…» alone is not a sentence to say
            return
        if not self.lang_ok and self._wrong_language(sent):
            LOG.info("reply: not in %s, stopped: %r", self.lang, sent)
            self.derailed, self.wrong_language = True, True
            return
        if not self.reply and self._repeats(sent):
            LOG.info("reply: repeating its last answer, stopped: %r", sent)
            self.derailed, self.repeated = True, True
            return
        # two sentences in a row that it had already said: the model is looping (one alone may be a poem's refrain)
        again = self._said_already(sent)
        if again and getattr(self, "_again", False):
            LOG.info("reply: saying the same sentences again, the model is looping: stopped: %r", sent)
            self.derailed = True
            self.question = None
            return
        self._again = again
        if META.search(sent):
            LOG.info("reply: the model is thinking aloud, stopped: %r", sent)
            self.derailed = True
            self.question = None
            return
        if self.question is not None:
            q, self.question = self.question, None
            await self._say_now(*q)
        if self.acted and sent.rstrip().endswith("?"):
            self.question = (emo, sent)
            return
        if CLOSER.search(sent):
            LOG.info("reply: empty closer dropped: %r", sent)
            return
        await self._say_now(emo, sent)

    async def _say_now(self, emo: str, sent: str):
        worked = {self.box.get(d.tool).kind if self.box.get(d.tool) else "" for d in self.box.turn_done if d.ok}
        if worked & {"kdesktop", "custom", "mcp"}:   # a K-Desktop command, a JSON or MCP tool may open, close, change the volume… anything but her own notes and timers
            worked |= {"open", "close", "volume", "media", "delete", "lookup"}
        if any(d.ok and self.box.get(d.tool) and self.box.get(d.tool).reads_only for d in self.box.turn_done):
            worked.add("lookup")                       # «I checked…» only after really looking something up
        if claims.no_ability(sent) and (self.fallback_tools or self.acted):
            if self.fallback_tools and not self.acted:
                # «I don't have that information»: the search too, whatever the meaning picked (for «De Eurogamer» it
                # picked two K-Desktop commands, and the model, made to call one of them, rambled in a loop)
                tools = self.fallback_tools + [t for t in self.box.web_tools() if t not in self.fallback_tools]
                LOG.info("claims: a chat said it can't (%r): tool turn with %s", sent, [t.name for t in tools])
                self.to_tools, self.derailed = tools, True
                return
            LOG.info("claims: «I can't» not said (tools were at hand): %r", sent)
            self.dropped = True
            return
        if claims.unfounded(sent, worked):
            if self.fallback_tools and not self.acted:
                LOG.info("claims: a chat claimed an action (%r): tool turn with %s", sent, [t.name for t in self.fallback_tools])
                self.to_tools, self.derailed = self.fallback_tools, True     # stops the chat; _chat goes on with the tools
                return
            LOG.info("claims: not said (no tool did it): %r", sent)
            self.dropped = True
            return
        self.reply.append(f"[{emo}] {sent}")
        await self.q.put((emo, sent))

    async def _chat(self, msgs):
        await self._stream(msgs, None, self._say)
        if self.to_tools:
            tools, self.to_tools, self.fallback_tools = self.to_tools, None, None
            self.derailed = False
            await self._tools(tools)
            return
        if self.derailed:
            await self._answer_plainly(msgs)


# the model thinking aloud («Wait, I should check the timer tool… Since the user is asking… Final answer:»): never said
META = re.compile(
    r"^\W*(wait\W+(i |let me|maybe|actually|the user|so |no,|that|but )|hmm+,? wait|let me (re|check|call|think|verify|try|see|look|use)|"
    r"but first\b|since the user|final answer|actually,? the tool|i should (not|just|check|call|say|use|answer)|"
    r"so i should (just|not|check|call|say|use|answer)|now i (need|will|should)|"
    r"i need to (check|call|see|use)|okay,? so (the|i)|the answer (is|should)|my (answer|response) (is|should))"
    r"|\bthe user (is|asks|asked|wants|said|says|might|may)\b|\b(list_?timers|set_?timer|set_?reminder|web_?search|read_?page|"
    r"find_?tools|date_?math|convert_?(units|currency)|now_?playing|media_?control|pc_?status|add_?note|find_?notes|open_?app)\b"
    r"|\b(tool call|function call|the tool\b|tool result|my tools?\b.*\b(call|use))"
    r"|\b(stick to|follow|in|use) (this|the) format\b|\bemojis?\b", re.I)          # talking about its instructions
LONG_PIECE = 220                    # characters: a longer piece is cut (a 35 s piece of code took long to start and drifted)
FIRST_ROUND_TOKENS = 300           # a tool call is short; held text beyond this was a silent 20 s wait
ANSWER_TOKENS = 700                 # after a tool's result: room to read a poem whole, not to ramble on (META stops that)

NOTHING = {"en": "[doubtful] Sorry, I couldn't get that done this time.", "es": "[doubtful] Perdona, esta vez no he podido conseguirlo."}
TEXT_CALL = re.compile(r"<\s*(tool_call|function\s*=)", re.I)
PARTIAL_CALL = re.compile(r"<\s*(t(o(o(l(_(c(a(l(l)?)?)?)?)?)?)?)?|f(u(n(c(t(i(o(n)?)?)?)?)?)?)?)?\s*$", re.I)
# empty offers small models end with: never said (asked aloud she would wait for an answer nobody gives)
CLOSER = re.compile(r"(anything else|can i help|how can i help|algo m[aá]s|en qu[eé] (m[aá]s )?(te )?puedo ayudar|te puedo ayudar en algo|"
                    r"let me know if you need|av[ií]same si necesitas)", re.I)


def sheet_text(written: str) -> str:
    """The answer as markdown for the sheet: without emotion tags, sound marks, thinking or tool calls written as text."""
    t = re.sub(r"<think>.*?</think>|</?think>", "", written, flags=re.S)
    m = TEXT_CALL.search(t)
    if m:
        t = t[:m.start()]
    t = TAG_RE.sub("", t)
    t = re.sub(r"\s*<(laugh|chuckle|giggle|sigh|gasp|yawn)>", "", t)
    t = re.sub(r"[ \t]+\n", "\n", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


class CodeFilter:
    """Takes the code blocks (between ``` fences) out of the streamed text: the rules say never to write code, the model
    writes it anyway, and «def sort numbers open bracket…» is nothing to hear. A fence split across pieces is held."""
    def __init__(self):
        self.inside, self.tail, self.skipped = False, "", 0

    def feed(self, piece: str) -> str:
        s, out = self.tail + piece, ""
        self.tail = ""
        while s:
            j = s.find("```")
            if j < 0:
                n = len(s) - len(s.rstrip("`"))          # maybe the start of a fence: wait for the rest
                if n:
                    self.tail, s = s[-n:], s[:-n]
                if self.inside:
                    self.skipped += len(s)
                else:
                    out += s
                break
            if self.inside:
                self.skipped += j
            else:
                out += s[:j] + " "
            self.inside = not self.inside
            s = s[j + 3:]
        return out


def parse_text_calls(text: str) -> list[dict]:
    """Qwen «coder» calls written as text: <function=name><parameter=x>value</parameter>… (even half closed)."""
    out = []
    for i, m in enumerate(re.finditer(r"<function=([\w.-]+)>(.*?)(?=</function>|<function=|$)", text, re.S)):
        args = {k: v.strip() for k, v in re.findall(r"<parameter=([\w.-]+)>(.*?)(?=</parameter>|<parameter=|</function>|$)", m.group(2), re.S)}
        out.append({"id": f"text_{i}", "name": m.group(1), "arguments": json.dumps(args, ensure_ascii=False)})
    return out


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text) if s.strip()]


def handled_ok(turn) -> bool:
    return True
