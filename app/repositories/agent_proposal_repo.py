"""Agent 行动提案仓储（AG-P5-02）。"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_proposal import AgentActionProposal
from app.repositories.base import dml_rowcount


class AgentActionProposalRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(self, proposal_id: int) -> Optional[AgentActionProposal]:
        return await self.db.get(AgentActionProposal, proposal_id)

    async def find_by_idempotency_key(
        self, user_id: int, idempotency_key: str
    ) -> Optional[AgentActionProposal]:
        stmt = select(AgentActionProposal).where(
            AgentActionProposal.user_id == user_id,
            AgentActionProposal.idempotency_key == idempotency_key,
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def create(self, data: dict) -> AgentActionProposal:
        obj = AgentActionProposal(**data)
        self.db.add(obj)
        await self.db.flush()
        await self.db.refresh(obj)
        return obj

    async def list_for_user(
        self,
        user_id: int,
        *,
        status: Optional[str] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[AgentActionProposal], int]:
        base = select(AgentActionProposal).where(AgentActionProposal.user_id == user_id)
        if status is not None:
            base = base.where(AgentActionProposal.status == status)
        total = (
            await self.db.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        stmt = (
            base.order_by(AgentActionProposal.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        items = list((await self.db.execute(stmt)).scalars().all())
        return items, int(total)

    async def expire_stale(self, user_id: int, now: datetime) -> int:
        """pending 且已过期 -> expired（读路径惰性回收）。"""
        stmt = (
            update(AgentActionProposal)
            .where(
                AgentActionProposal.user_id == user_id,
                AgentActionProposal.status == "pending",
                AgentActionProposal.expires_at <= now,
            )
            .values(status="expired", updated_at=now)
        )
        result = await self.db.execute(stmt)
        return dml_rowcount(result)
