"""Agent 行动提案模型（AG-P5-02）。

提案保存 Skill 写操作的输入、预览 diff、影响范围、过期时间与幂等键，
审批前不产生任何业务副作用（仅状态机流转；实际执行由后续 AG-P5-04
低风险站内写入等条目接入）。状态机：pending -> approved | rejected，或
pending 过期 -> expired；终态不可再流转。
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime as _DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timezone import now_utc
from app.database import Base
from app.models.types import JSONDict

DateTime = _DateTime(timezone=True)


class AgentActionProposal(Base):
    """用户级 Agent 行动提案：待审批写操作的完整快照。"""

    __tablename__ = "agent_action_proposals"
    __table_args__ = (
        # 幂等键按用户去重：同一 Skill 重复提交同一提案时只保留一条
        UniqueConstraint("user_id", "idempotency_key", name="uq_proposal_user_idemkey"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Skill 名（对应 AG-P5-01 注册表 / 未来行动能力标识）
    skill: Mapped[str] = mapped_column(String(64), nullable=False)
    # 风险分级：read 不进入提案；其余四级之一（服务层白名单校验）
    risk: Mapped[str] = mapped_column(String(32), nullable=False)
    # 保存输入（Skill 参数快照）
    input_payload: Mapped[dict] = mapped_column(JSONDict, nullable=False)
    # 预览 diff（结构化，审批 UI 展示「将修改什么」）
    preview_diff: Mapped[Optional[dict]] = mapped_column(JSONDict, nullable=True)
    # 影响范围（如涉及的资源类型 / 目标 ID / 条目数量）
    impact_scope: Mapped[Optional[dict]] = mapped_column(JSONDict, nullable=True)
    # 幂等键（同用户唯一）
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    # 状态机：pending / approved / rejected / expired
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    def __repr__(self) -> str:
        return (
            f"<AgentActionProposal(id={self.id}, user_id={self.user_id}, "
            f"skill='{self.skill}', status='{self.status}')>"
        )
