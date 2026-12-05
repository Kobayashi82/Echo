"""Echo's tools (docs/herramientas.md). The program runs them, never the model: a tool is offered only when it fits the
order (chooser.py), its arguments are checked, risky ones ask first, everything goes to the activity, undo when it can.

A tool:
    name        snake_case, what the model calls
    topic       for Ajustes › Herramientas (time, calc, weather, web, pc, notes, memory)
    title       {"es": ..., "en": ...} for people
    description for the model: short, English
    examples    phrases that ask for it (Spanish and English): they decide when it is offered
    params      JSON-schema properties; required = those without "default"
    risk        "safe" (never asks) | "once" (asks until «sí, y no vuelvas a preguntar») | "always"
    reads_only  only looks something up (the model answers with what it returns)
    kind        what it does, for checking what she claims: "timer", "note", "open", "volume", "media", "memory"…
    run(args, ctx) -> Result
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Result:
    ok: bool
    text: str                                   # for the model (English, short, facts)
    undo: Callable[[], str] | None = None       # takes it back; returns what was undone (for the model)
    data: dict = field(default_factory=dict)


@dataclass
class Tool:
    name: str
    topic: str
    title: dict
    description: str
    examples: list[str]
    run: Callable[[dict, Any], Result]
    params: dict = field(default_factory=dict)
    risk: str = "safe"
    reads_only: bool = False
    kind: str = ""
    timeout: float = 20.0

    @property
    def required(self) -> list[str]:
        return [k for k, v in self.params.items() if "default" not in v]

    def schema(self) -> dict:
        """The OpenAI function definition: the only thing the model sees of it."""
        props = {k: {kk: vv for kk, vv in v.items() if kk != "default"} for k, v in self.params.items()}
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": props, "required": self.required}}}


def fail(text: str) -> Result:
    return Result(False, text)


def ok(text: str, undo: Callable[[], str] | None = None, **data) -> Result:
    return Result(True, text, undo, data)
