"""Offline tests of the public model stream and actual HTTPX response handling."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from app.services import auxilio_agent
from app.services.llm_client import stream_chat


async def replay(monkeypatch, raw, provider="openai"):
    client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=raw.encode()))
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw)
    )
    stream = stream_chat(
        [{"role": "user", "content": "hello"}],
        overrides={
            "provider": provider,
            "base_url": "https://example.invalid",
            "api_key": "offline",
            "model": "demo",
        },
    )
    return [event async for event in stream]


async def test_multiline_done_and_invalid_json(monkeypatch):
    raw = (
        ":ping\r\ndata:bad\r\n\r\n"
        'data:{"choices":\r\ndata: [{"delta":{"content":"甲"}}]}\r\n\r\n'
        'data:[DONE]\n\ndata: {"choices":[{"delta":{"content":"乙"}}]}\n\n'
    )
    assert await replay(monkeypatch, raw) == [
        {"type": "delta", "text": "甲"},
        {"type": "done"},
    ]


@pytest.mark.parametrize("usage_first", [True, False])
async def test_finish_and_usage(monkeypatch, usage_first):
    usage = 'data: {"choices":[],"usage":{"total_tokens":3}}\n\n'
    finish = 'data: {"choices":[{"delta":{"content":"甲"},"finish_reason":"stop"}]}\n\n'
    late = 'data: {"choices":[{"delta":{"content":"乙"}}]}\n\n'
    raw = (usage + finish if usage_first else finish + late + usage) + "data:[DONE]\n\n"
    events = await replay(monkeypatch, raw)
    assert [e["total_tokens"] for e in events if e["type"] == "usage"] == [3]
    assert [e["text"] for e in events if e["type"] == "delta"] == ["甲"]
    assert events[-1] == {"type": "done"}


async def test_tool_calls_before_usage(monkeypatch):
    def event(fn, finish=None):
        delta = {"tool_calls": [{"index": 0, "id": "a", "function": fn}]}
        choice = {"delta": delta, "finish_reason": finish}
        return "data:" + json.dumps({"choices": [choice]}) + "\n\n"

    raw = event({"name": "search", "arguments": '{"x":'})
    raw += event({"arguments": "1}"}, "tool_calls")
    raw += 'data: {"usage":{"total_tokens":5}}\n\ndata: [DONE]\n\n'
    events = await replay(monkeypatch, raw)
    assert [e["type"] for e in events] == ["usage", "tool_calls", "done"]
    assert events[1]["calls"] == [{"id": "a", "name": "search", "arguments": '{"x":1}'}]


async def test_anthropic_multiline_and_stop(monkeypatch):
    start = 'data:{"type":"content_block_start","content_block":{"type":"text"}}\n\n'
    delta = (
        'data:{"type":"content_block_delta",\n'
        'data:"delta":{"type":"text_delta","text":"甲"}}\n\n'
    )
    raw = start + delta + 'data:{"type":"message_stop"}\n\n' + delta
    events = await replay(monkeypatch, raw, "anthropic")
    assert [e["text"] for e in events if e["type"] == "delta"] == ["甲"]
    assert events[-1] == {"type": "done"}


async def test_oversized_event_fails_closed(monkeypatch):
    events = await replay(monkeypatch, "data:" + "x" * 1_048_576)
    assert events == [{"type": "error", "message": "sse_event_too_large"}]


async def test_auxilio_receives_only_pre_done_text(monkeypatch):
    raw = 'data:{"choices":\ndata:[{"delta":{"content":"甲"}}]}\n\ndata:[DONE]\n\n'
    client = httpx.AsyncClient
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, content=(raw + raw).encode())
    )
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw)
    )
    monkeypatch.setattr(
        auxilio_agent.AuxilioService,
        "analyze_learning_profile",
        AsyncMock(return_value={}),
    )
    monkeypatch.setattr(auxilio_agent.settings, "LLM_DAILY_BUDGET", 0)
    monkeypatch.setattr(
        auxilio_agent,
        "_user_llm_overrides",
        AsyncMock(return_value={"provider": "openai", "api_key": "offline"}),
    )
    history = [{"role": "user", "content": "hello"}]
    user = SimpleNamespace(id=1, username="demo")
    stream = auxilio_agent.run_chat(AsyncMock(), user, history)
    assert [ev async for ev in stream] == [
        {"type": "delta", "text": "甲"},
        {"type": "done", "title": "hello"},
    ]


async def test_partial_usage_and_malformed_choice(monkeypatch):
    events = await replay(
        monkeypatch,
        'data:{"choices":[null]}\n\n'
        'data:{"usage":{"prompt_tokens":"5","completion_tokens":2}}\n\n'
        'data:[DONE]\n\n',
    )
    assert events[0]["total_tokens"] == 7
    assert events[-1]["type"] == "done"
