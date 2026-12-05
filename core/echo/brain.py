"""Echo's mind around the LLM: the conversation (kept across restarts), what she remembers, the fixed phrases, the
instructions of each turn and what she learns afterwards. The server streams the reply; this decides what goes in."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

from . import config as cfgmod
from . import rules, store
from .llm import LLM
from .memory import LEARN_PROMPT, LEARNED_IMPORTANCE, LEARNED_PER_EXCHANGE, REPHRASE_PROMPT, SAID_IMPORTANCE, Memory, parse_candidates
from .meaning import Meaning

LOG = logging.getLogger("echo")
CONVERSATION = "conversation.json"
ARCHIVE = "conversations.jsonl"


def activity(kind: str, what: str, **extra):
    """One line of what she did, for Ajustes › Actividad."""
    store.append_jsonl("activity.jsonl", {"t": store.now(), "kind": kind, "what": what, **extra})


class Brain:
    def __init__(self, core):
        self.core = core                       # for cfg and send()
        self.llm = LLM(lambda: core.cfg, lambda key: core.send({"type": "status", "key": key}))
        self.meaning = Meaning()
        self.memory = Memory(self.meaning)
        self.history: list[dict] = []          # {"role", "content", "t"}
        self._learning: asyncio.Task | None = None
        self._to_learn: list[tuple[str, str]] = []        # exchanges waiting for a quiet moment to learn from
        self._context = ""                                  # what changes every turn, on the last user message
        self._event: str | None = None                      # what she must tell by herself (a timer went off)
        self._suffix = ""                                   # the language reminder, after the user's words
        self._load_conversation()

    @property
    def cfg(self) -> dict:
        return self.core.cfg

    # ---------- conversation ----------
    def _load_conversation(self):
        saved = store.read_json(CONVERSATION, [])
        hours = self.cfg["llm"].get("new_topic_hours", 6)
        if saved and time.time() - saved[-1].get("t", 0) > hours * 3600:
            store.append_jsonl(ARCHIVE, {"ended": saved[-1].get("t"), "messages": saved})
            saved = []
            store.write_json(CONVERSATION, [])
        self.history = saved
        if saved:
            LOG.info("conversation: %d messages restored", len(saved))

    def _save_conversation(self):
        store.write_json(CONVERSATION, self.history[-400:])

    def add(self, role: str, content: str):
        hours = self.cfg["llm"].get("new_topic_hours", 6)
        if self.history and time.time() - self.history[-1].get("t", 0) > hours * 3600:
            self.forget_conversation()
        self.history.append({"role": role, "content": content, "t": time.time()})
        self._save_conversation()

    def forget_conversation(self):
        if self.history:
            store.append_jsonl(ARCHIVE, {"ended": self.history[-1].get("t"), "messages": self.history})
        self.history = []
        self._save_conversation()

    # ---------- a turn ----------
    async def prepare(self, said: str | None, note: str | None = None) -> list[dict]:
        """The messages for the LLM: who she is, the history, and, on the last user message only, what changes every
        turn (time, what she remembers, notes of what was just done). Memory phrases («recuerda que…») act first.
        said=None: an event she tells by herself (a timer going off): no user message is kept."""
        notes = []
        if said:
            rule = await self._rules(said)
            if rule:
                notes.append(rule)
            self.add("user", said)
        if note and said:
            notes.append(note)
        self._event = note if not said else None
        recalled = []
        if said and self.cfg["memory"].get("enabled", True):
            try:
                recalled = await asyncio.get_running_loop().run_in_executor(
                    self.core.cpu_pool, self.memory.recall, said, self.cfg["memory"].get("recall", 4))
            except Exception:
                LOG.exception("memory: recall failed")
        # The system prompt and the history stay byte-identical from turn to turn, so the server reuses what it already
        # read (its prompt cache); what changes every turn rides on the last user message only.
        language = cfgmod.language_rule(self.cfg)
        context = ["Now it is " + datetime.now().strftime("%A, %d %B %Y, %H:%M") + "."]
        where = (self.cfg.get("tools", {}).get("location") or "").strip()
        if where:
            context.append(f"The user is in {where}.")
        if recalled:
            context.append("What you remember about the user (use it only if it fits, never list it): " +
                           " ".join(m["text"] for m in recalled))
            LOG.info("memory: recalled %s", [m["text"] for m in recalled])
        context += notes
        self._suffix = f"\n[Answer in {language}.]"          # after the user's words: what comes last weighs most
        self._context = "[Context: " + " ".join(context) + "]"
        return self.prepare_messages(said, keep=self.cfg["llm"]["history_turns"] * 2, event=said is None)

    def prepare_messages(self, said: str | None, keep: int, event: bool = False) -> list[dict]:
        """System + the last `keep` messages, the context on the last user message (built by prepare())."""
        msgs = [{"role": "system", "content": cfgmod.system_prompt(self.cfg)}]
        window = self._window(keep) if keep >= 10 else self._last(keep)
        msgs += [{"role": m["role"], "content": m["content"]} for m in window]
        if event or not msgs[-1]["role"] == "user":
            # something happened (a timer went off): not the user talking, her program asking her to say it now
            msgs.append({"role": "user", "content": self._context + "\n(This is not the user: your program.) " + (self._event or "")})
        else:
            msgs[-1] = {"role": "user", "content": self._context + "\n" + msgs[-1]["content"] + self._suffix}
        return msgs

    def _last(self, n: int) -> list[dict]:
        """Exactly the last n messages (a tool turn: short and quick to read), starting at a user message."""
        h = self.history[-n:]
        while h and h[0]["role"] != "user":
            h = h[1:]
        return h

    def _window(self, n: int) -> list[dict]:
        """The last n messages, starting at a user message and moving in whole pairs, so the start of what the
        server sees only changes once in a while (every 10 exchanges), not every turn."""
        h = self.history
        if len(h) <= n:
            return h
        start = len(h) - n
        start -= start % 20            # step back to a block boundary: same prefix for 10 exchanges in a row
        while start < len(h) and h[start]["role"] != "user":
            start += 1
        return h[start:]

    def retract(self, said: str) -> bool:
        """Takes back the last user message (you were still talking: it is merged with what followed)."""
        if self.history and self.history[-1]["role"] == "user" and self.history[-1]["content"] == said:
            self.history.pop()
            self._save_conversation()
            return True
        return False

    def finish(self, said: str, reply: str, complete: bool = True, event: bool = False):
        self.add("assistant", reply + ("" if complete else " …"))
        if complete and not event and self.cfg["memory"].get("enabled", True) and self.cfg["memory"].get("learn", True):
            self._to_learn.append((said, reply))
            self._schedule_learning()

    # Learning uses the same model, which serves one request at a time: done right after a reply it made your next
    # question wait. Now it waits for a quiet moment (no talk for LEARN_AFTER s), takes the pending exchanges together,
    # and gives way the moment you talk again (what it hadn't finished is tried again later).
    LEARN_AFTER = 20

    def _schedule_learning(self):
        if self._learning and not self._learning.done():
            self._learning.cancel()
        self._learning = asyncio.create_task(self._learn_when_quiet())

    def busy(self):
        """You started talking or she is answering: stop learning now."""
        if self._learning and not self._learning.done():
            self._learning.cancel()
        if self._to_learn:
            self._learning = None

    def resume(self):
        if self._to_learn:
            self._schedule_learning()

    async def _learn_when_quiet(self):
        try:
            await asyncio.sleep(self.LEARN_AFTER)
            batch, self._to_learn = self._to_learn[-6:], []
            try:
                await self._learn(batch)
            except asyncio.CancelledError:
                self._to_learn = batch + self._to_learn       # interrupted: keep them for the next quiet moment
                raise
        except asyncio.CancelledError:
            pass

    # ---------- fixed phrases ----------
    async def _rules(self, said: str) -> str | None:
        """Does what a fixed phrase asks; returns a note for her instructions so she can say it in her own words."""
        if not self.cfg["memory"].get("enabled", True):
            return None
        loop = asyncio.get_running_loop()
        what = rules.remember(said)
        if what:
            facts = await self._rephrase(what)
            saved = []
            for f in facts:
                m, new = await loop.run_in_executor(self.core.cpu_pool, lambda f=f: self.memory.add(f["text"], f["kind"], SAID_IMPORTANCE, "said"))
                saved.append(m["text"])
                activity("memory", "remembered", text=m["text"], via="rule", new=new)
            await self.core.send({"type": "memories_changed"})
            LOG.info("memory: remembered %s", saved)
            return ("[You have just saved this to your memory because the user asked: " + " ".join(saved) +
                    " Confirm it briefly and naturally.]")
        what = rules.forget(said)
        if what:
            found = await loop.run_in_executor(self.core.cpu_pool, self.memory.find, what)
            if not found:
                return "[The user asked you to forget something, but you had nothing like that in your memory. Say so briefly.]"
            for m in found:
                self.memory.remove(m["id"])
                activity("memory", "forgot", text=m["text"], via="rule")
            await self.core.send({"type": "memories_changed"})
            LOG.info("memory: forgot %s", [m["text"] for m in found])
            return ("[You have just erased this from your memory because the user asked: " + " ".join(m["text"] for m in found) +
                    " Confirm it briefly.]")
        if rules.what_you_know(said):
            items = self.memory.all()[:40]
            if not items:
                return "[Your memory about the user is empty so far. Say so, warmly.]"
            return ("[The user asks what you know about them. Everything in your memory:\n" +
                    "\n".join(f"- {m['text']}" for m in items) + "\nTell it naturally, in a few sentences, not as a list.]")
        return None

    async def _rephrase(self, what: str) -> list[dict]:
        """«mi gata se llama Luna y tiene 3 años» -> short facts in English; kept as said if the model fails."""
        try:
            reply = await self.llm.complete([{"role": "system", "content": REPHRASE_PROMPT}, {"role": "user", "content": what}],
                                            temperature=0.1, max_tokens=160, timeout=15)
            facts = [f for f in parse_candidates(reply) if self.memory.grounded(f["text"], what)][:3]
            if facts:
                return facts
        except Exception as e:
            LOG.warning("memory: rephrase failed (%s): kept as said", e)
        return [{"text": f"The user said: {what}", "kind": "fact"}]

    # ---------- learning after an exchange ----------
    async def _learn(self, batch: list[tuple[str, str]]):
        batch = [(s, r) for s, r in batch if len(s.split()) >= 3]
        if not batch:
            return
        said = " ".join(s for s, _ in batch)              # what the facts must come from
        try:
            known = [m["text"] for m in self.memory.all()[:30]]
            text = ("Already known:\n" + "\n".join(f"- {k}" for k in known) + "\n\n" if known else "")
            text += "The exchange:\n" + "\n".join(f"User: {s}\nAssistant: {r}" for s, r in batch)
            out = await self.llm.complete([{"role": "system", "content": LEARN_PROMPT}, {"role": "user", "content": text}],
                                          temperature=0.1, max_tokens=200)
            loop = asyncio.get_running_loop()
            learned = []
            for f in parse_candidates(out):
                if len(learned) >= LEARNED_PER_EXCHANGE * len(batch):
                    break
                ok = await loop.run_in_executor(self.core.cpu_pool, self.memory.grounded, f["text"], said)
                if not ok:
                    LOG.info("memory: not grounded, skipped %r", f["text"])
                    continue
                m, new = await loop.run_in_executor(
                    self.core.cpu_pool, lambda f=f: self.memory.add(f["text"], f["kind"], min(f["importance"], LEARNED_IMPORTANCE), "learned"))
                if new:
                    learned.append(m["text"])
                    activity("memory", "learned", text=m["text"], via="ai")
            if learned:
                LOG.info("memory: learned %s", learned)
                await self.core.send({"type": "memories_changed"})
        except asyncio.CancelledError:
            raise
        except Exception as e:
            LOG.warning("memory: learning failed: %s", e)
