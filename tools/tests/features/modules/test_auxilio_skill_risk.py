"""AG-P5-01 Skill 风险分级：声明必填 + 非只读拦截测试。"""

from __future__ import annotations

import json

import pytest

from app.services import auxilio_agent
from app.services.auxilio_agent import (
    SKILL_RISK_LEVELS,
    TOOL_REGISTRY,
    ToolSpec,
)


async def _async_dummy_handler(db, user, args):  # pragma: no cover - 不应被调用
    raise AssertionError("handler should not run")


def test_all_registered_tools_declare_valid_risk_and_permission():
    for spec in TOOL_REGISTRY.values():
        assert spec.risk in SKILL_RISK_LEVELS
        if spec.risk == "read":
            assert spec.required_permission is None
        else:
            assert spec.required_permission


def test_tool_spec_rejects_unknown_risk_level():
    with pytest.raises(ValueError, match="invalid risk"):
        ToolSpec(
            name="bad",
            description="d",
            parameters={"type": "object", "properties": {}},
            handler=_async_dummy_handler,
            risk="super-admin",
            required_permission=None,
        )


def test_non_read_tool_requires_permission():
    with pytest.raises(ValueError, match="required_permission"):
        ToolSpec(
            name="write_without_perm",
            description="d",
            parameters={"type": "object", "properties": {}},
            handler=_async_dummy_handler,
            risk="personal-write",
            required_permission=None,
        )


def test_write_tool_with_permission_is_accepted():
    spec = ToolSpec(
        name="save_note",
        description="d",
        parameters={"type": "object", "properties": {}},
        handler=_async_dummy_handler,
        risk="personal-write",
        required_permission="notes:write",
    )
    assert spec.is_read_only is False
    assert spec.risk == "personal-write"


@pytest.mark.asyncio
async def test_execute_tool_blocks_non_read_skill_before_handler(monkeypatch):
    async def explosive(db, user, args):  # pragma: no cover - 不应被调用
        raise AssertionError("handler must not run without approval")

    spec = ToolSpec(
        name="test_destructive_skill",
        description="d",
        parameters={"type": "object", "properties": {}},
        handler=explosive,
        risk="destructive",
        required_permission="admin:confirm",
    )
    monkeypatch.setitem(auxilio_agent.TOOL_REGISTRY, "test_destructive_skill", spec)

    result = json.loads(
        await auxilio_agent.execute_tool(
            "test_destructive_skill", "{}", None, None  # type: ignore[arg-type]
        )
    )
    assert result["error"] == "tool requires approval: test_destructive_skill"
    assert result["risk"] == "destructive"
