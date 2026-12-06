"""The LLM: an OpenAI-compatible server (Llama-Swap, llama.cpp…). Streaming for her replies, one-shot for small jobs
(learning memories, rephrasing). Starts the server with llm.start_command when it does not answer."""
from __future__ import annotations

import asyncio
import time
import json
import logging
import subprocess
from pathlib import Path
from typing import AsyncIterator, Callable

import httpx

LOG = logging.getLogger("echo")


class LLM:
    def __init__(self, get_cfg: Callable[[], dict], on_status: Callable[[str], object] | None = None):
        self._cfg = get_cfg           # always the live config (settings may change it)
        self._on_status = on_status
        self._starting: asyncio.Lock | None = None
        self._alive_at = 0.0          # when the server last answered: no need to ask again for a few seconds

    @property
    def cfg(self) -> dict:
        return self._cfg()["llm"]

    def _url(self, path: str) -> str:
        return self.cfg["url"].rstrip("/") + path

    async def stream(self, messages: list[dict], **opts) -> AsyncIterator[str]:
        c = self.cfg
        body = {"model": c["model"], "messages": messages, "stream": True,
                "temperature": opts.get("temperature", c["temperature"]), "max_tokens": opts.get("max_tokens", c["max_tokens"]),
                "presence_penalty": c.get("presence_penalty", 0.5)}
        await self.ensure()
        async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=5)) as cli:
            async with cli.stream("POST", self._url("/chat/completions"), json=body) as r:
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

    async def events(self, messages: list[dict], tools: list[dict] | None = None, **opts):
        """Streams a turn that may call tools: yields {"text": piece} as it is written, then, if the model called
        tools, one {"tool_calls": [{"id", "name", "arguments"}]} at the end."""
        c = self.cfg
        body = {"model": opts.get("model") or c["model"], "messages": messages, "stream": True,
                "temperature": opts.get("temperature", c["temperature"]), "max_tokens": opts.get("max_tokens", c["max_tokens"]),
                "presence_penalty": c.get("presence_penalty", 0.5)}
        if tools:
            body["tools"] = tools
            if opts.get("tool_choice"):
                body["tool_choice"] = opts["tool_choice"]
        await self.ensure()
        calls: dict[int, dict] = {}
        async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=5)) as cli:
            async with cli.stream("POST", self._url("/chat/completions"), json=body) as r:
                if r.status_code >= 400:
                    raise RuntimeError(f"LLM {r.status_code}: {(await r.aread()).decode(errors='replace')[:300]}")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if chunk.get("timings"):
                        tm = chunk["timings"]
                        LOG.info("llm: read %s tokens in %.0f ms (%s cached), wrote %s in %.0f ms%s",
                                 tm.get("prompt_n"), tm.get("prompt_ms", 0), tm.get("cache_n", "?"), tm.get("predicted_n"),
                                 tm.get("predicted_ms", 0), " with tools" if tools else "")
                    try:
                        delta = chunk["choices"][0]["delta"]
                    except (KeyError, IndexError):
                        continue
                    if delta.get("content"):
                        yield {"text": delta["content"]}
                    for tc in delta.get("tool_calls") or []:
                        slot = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                        slot["id"] = tc.get("id") or slot["id"]
                        fn = tc.get("function") or {}
                        slot["name"] += fn.get("name") or ""
                        slot["arguments"] += fn.get("arguments") or ""
        if calls:
            yield {"tool_calls": [dict(v, id=v["id"] or f"call_{i}") for i, v in sorted(calls.items())]}

    async def choose(self, messages: list[dict], letters: str) -> str | None:
        """One letter out of `letters` (the most likely of them), for the quick decisions; None if it can't tell."""
        c = self.cfg
        body = {"model": c["model"], "messages": messages, "stream": False, "temperature": 0, "max_tokens": 1,
                "logprobs": True, "top_logprobs": 10}
        await self.ensure()
        async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=5)) as cli:
            r = await cli.post(self._url("/chat/completions"), json=body)
            r.raise_for_status()
            ch = r.json()["choices"][0]
        try:
            tops = ch["logprobs"]["content"][0]["top_logprobs"]
            for t in sorted(tops, key=lambda x: -x["logprob"]):
                tok = t["token"].strip().upper()
                if len(tok) == 1 and tok in letters:
                    return tok
        except (KeyError, IndexError, TypeError):
            pass
        tok = (ch["message"].get("content") or "").strip().upper()[:1]
        return tok if tok and tok in letters else None

    async def complete(self, messages: list[dict], temperature: float = 0.1, max_tokens: int = 200, timeout: float = 30) -> str:
        c = self.cfg
        body = {"model": c["model"], "messages": messages, "stream": False, "temperature": temperature, "max_tokens": max_tokens,
                "presence_penalty": c.get("presence_penalty", 0.5)}
        await self.ensure()
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=5)) as cli:
            r = await cli.post(self._url("/chat/completions"), json=body)
            r.raise_for_status()
            return r.json()["choices"][0]["message"].get("content") or ""

    async def loaded(self) -> bool | None:
        """Whether the model is in memory now (Llama-Swap's /running); None when the server can't tell."""
        base = self.cfg["url"].rstrip("/")
        base = base[:-3] if base.endswith("/v1") else base
        try:
            async with httpx.AsyncClient(timeout=2) as cli:
                r = await cli.get(base + "/running")
                if r.status_code != 200:
                    return None
                running = [m.get("model", "") for m in r.json().get("running", []) if m.get("state", "ready") == "ready"]
                want = self.cfg["model"].split(":")[0]
                return any(m.split(":")[0] == want for m in running)
        except Exception:
            return None

    async def unload(self) -> bool:
        """Frees the GPU from her model (Llama-Swap's per-model unload): only hers, never the others (Radio Slop's)."""
        if not await self.loaded():
            return False
        base = self.cfg["url"].rstrip("/")
        base = base[:-3] if base.endswith("/v1") else base
        try:
            async with httpx.AsyncClient(timeout=3) as cli:
                r = await cli.post(f"{base}/api/models/unload/{self.cfg['model'].split(':')[0]}")
            LOG.info("llm: model unloaded (%s)", r.status_code)
            return r.status_code == 200
        except Exception as e:
            LOG.info("llm: unload failed: %s", e)
            return False

    async def warm(self):
        """Loads the model (or keeps it loaded): a one-token request. Quiet when it fails."""
        try:
            await self.complete([{"role": "user", "content": "hi"}], max_tokens=1, timeout=120)
        except Exception as e:
            LOG.info("llm: warm-up failed: %s", e)

    async def models(self) -> list[str]:
        async with httpx.AsyncClient(timeout=3) as cli:
            r = await cli.get(self._url("/models"))
            return [x["id"] for x in r.json().get("data", [])]

    async def ensure(self):
        """The server answers, or it is started (once, even if several requests wait for it)."""
        if await self._alive():
            return
        self._starting = self._starting or asyncio.Lock()
        async with self._starting:
            if await self._alive():
                return
            cmd = self.cfg.get("start_command")
            if not cmd or not Path(cmd).exists():
                raise RuntimeError("El servidor del LLM no responde en " + self._url("/models"))
            if self._on_status:
                await self._on_status("starting_llm")
            LOG.info("llm: starting %s", cmd)
            subprocess.Popen(["wscript.exe", cmd], cwd=str(Path(cmd).parent))
            for _ in range(60):
                await asyncio.sleep(1)
                if await self._alive():
                    return
            raise RuntimeError("El LLM no arrancó")

    async def _alive(self) -> bool:
        # asked before every request it cost 150-250 ms each, 3 or 4 times in a tool turn: an answer is good for 20 s
        if time.monotonic() - self._alive_at < 20:
            return True
        try:
            async with httpx.AsyncClient(timeout=3) as cli:
                (await cli.get(self._url("/models"))).raise_for_status()
            self._alive_at = time.monotonic()
            return True
        except Exception:
            self._alive_at = 0.0
            return False
