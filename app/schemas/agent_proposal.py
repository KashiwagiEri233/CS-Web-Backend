"""Agent 行动提案出入参（AG-P5-02）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.base import TZModel

DEFAULT_EXPIRES_MINUTES = 60 * 24  # 默认 24 小时过期


class AgentProposalCreateIn(BaseModel):
    """创建提案入参。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    skill: str = Field(min_length=1, max_length=64)
    risk: str = Field(
        max_length=32,
        description=(
            "非 read 风险级别：personal-write / shared-write / "
            "external-write / destructive"
        ),
    )
    input_payload: dict[str, Any] = Field(description="Skill 输入参数快照")
    preview_diff: Optional[dict[str, Any]] = Field(
        default=None, description="预览 diff（结构化）"
    )
    impact_scope: Optional[dict[str, Any]] = Field(
        default=None, description="影响范围（结构化）"
    )
    idempotency_key: str = Field(min_length=1, max_length=128)
    expires_in_minutes: int = Field(
        default=DEFAULT_EXPIRES_MINUTES, ge=1, le=60 * 24 * 7
    )


class AgentProposalDecisionIn(BaseModel):
    """审批决定入参：approve / reject（仅状态流转，不产生业务副作用）。"""

    model_config = ConfigDict(extra="forbid")

    action: str = Field(description="approve | reject")


class AgentActionProposalOut(TZModel):
    """提案出参。"""

    id: int
    user_id: int
    skill: str
    risk: str
    input_payload: dict[str, Any]
    preview_diff: Optional[dict[str, Any]] = None
    impact_scope: Optional[dict[str, Any]] = None
    idempotency_key: str
    status: str
    expires_at: datetime
    decided_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
