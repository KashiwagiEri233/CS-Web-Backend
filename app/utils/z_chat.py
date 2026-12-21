"""OpenAI-compatible chat decoding. No transport, credentials or tool execution."""

from __future__ import annotations

import json
from typing import Any

__version__ = "0.1.0"


def _mapping(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _choice(data: dict) -> dict:
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        return _mapping(choices[0])
    return {}


def _tokens(value: Any) -> int:
    if (
        isinstance(value, str)
        and value.isascii()
        and value.isdigit()
        and len(value) <= 18
    ):
        return int(value)
    return value if type(value) is int and value >= 0 else 0


def _usage(raw: Any) -> dict | None:
    usage = _mapping(raw)
    if not usage:
        return None
    prompt = _tokens(usage.get("prompt_tokens"))
    completion = _tokens(usage.get("completion_tokens"))
    return {
        **usage,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": _tokens(usage.get("total_tokens")) or prompt + completion,
    }


def read_message(data: dict) -> dict:
    """Read a complete response without interpreting provider-specific metadata."""
    choice = _choice(data)
    message = _mapping(choice.get("message"))
    if not message:
        raise ValueError("Missing chat message")
    return {
        "content": _text(message.get("content")),
        "reasoning_content": _text(message.get("reasoning_content")) or None,
        "has_tools": bool(message.get("tool_calls")),
        "finish_reason": choice.get("finish_reason"),
        "usage": _usage(data.get("usage")),
    }


class ChatDecoder:
    """Consume SSE data payloads. Keep usage after finish, but ignore late text."""

    def __init__(self, *, collect_tools: bool = False) -> None:
        self.finished = False
        self.done = False
        self.usage: dict | None = None
        self._collect = collect_tools
        self._calls: dict[int, dict[str, str]] = {}

    def feed(self, payload: str) -> str:
        if self.done or payload.strip() == "[DONE]":
            self.done = True
            return ""
        try:
            data = _mapping(json.loads(payload))
        except json.JSONDecodeError:
            return ""
        if self.usage is None:
            self.usage = _usage(data.get("usage"))
        if self.finished:
            return ""
        choice = _choice(data)
        delta = _mapping(choice.get("delta"))
        self.finished = bool(choice.get("finish_reason"))
        calls = delta.get("tool_calls")
        if self._collect and isinstance(calls, list):
            for item in calls:
                part = _mapping(item)
                index = part.get("index", 0)
                fn = _mapping(part.get("function"))
                if type(index) is not int or index < 0 or not fn:
                    continue
                call = self._calls.setdefault(
                    index, {"id": f"call_{index}", "name": "", "arguments": ""}
                )
                call["id"] = _text(part.get("id")) or call["id"]
                call["name"] += _text(fn.get("name"))
                call["arguments"] += _text(fn.get("arguments"))
        return _text(delta.get("content"))

    def calls(self) -> list[dict[str, str]]:
        return [self._calls[i].copy() for i in sorted(self._calls)]
