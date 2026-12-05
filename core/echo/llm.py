"""The LLM: an OpenAI-compatible server (Llama-Swap, llama.cpp…). Streaming for her replies, one-shot for small jobs
(learning memories, rephrasing). Starts the server with llm.start_command when it does not answer."""
from __future__ import annotations

import asyncio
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

    @property
    def cfg(self) -> dict:
        return self._cfg()["llm"]

    def _url(self, path: str) -> str:
        return self.cfg["url"].rstrip("/") + path

    async def stream(self, messages: list[dict], **opts) -> AsyncIterator[str]:
        c = self.cfg
        body = {"model": c["model"], "messages": messages, "stream": True,
                "temperature": opts.get("temperature", c["temperature"]), "max_tokens": opts.get("max_tokens", c["max_tokens"])}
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

    async def complete(self, messages: list[dict], temperature: float = 0.1, max_tokens: int = 200, timeout: float = 30) -> str:
        c = self.cfg
        body = {"model": c["model"], "messages": messages, "stream": False, "temperature": temperature, "max_tokens": max_tokens}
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
        try:
            async with httpx.AsyncClient(timeout=3) as cli:
                (await cli.get(self._url("/models"))).raise_for_status()
            return True
        except Exception:
            return False
