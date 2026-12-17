"""Agent 行动提案服务（AG-P5-02）。

职责：创建待审批提案（幂等 / 校验）、按用户查询、审批决定流转。
**审批前不产生业务副作用**：本服务只读写 `agent_action_proposals` 表，
不调用任何 Skill handler；实际执行由后续 AG-P5-04 等条目在审批通过后接入。

状态机：pending -> approved | rejected；pending 到期 -> expired；终态不可流转。
"""

from __future__ import annotations

from datetime import timedelta
from typing import Optional

from app.core.exceptions import AuthorizationException, NotFoundException
from app.core.timezone import now_utc
from app.models.agent_proposal import AgentActionProposal
from app.models.user import User
from app.repositories.agent_proposal_repo import AgentActionProposalRepository

# 可提案的风险级别（AG-P5-01）：read 不产生副作用，不需要提案
PROPOSAL_RISKS = frozenset(
    {"personal-write", "shared-write", "external-write", "destructive"}
)

DECISION_ACTIONS = {"approve": "approved", "reject": "rejected"}
PROPOSAL_STATUSES = frozenset({"pending", "approved", "rejected", "expired"})
_DEFAULT_EXPIRY_MINUTES = 60 * 24


class AgentActionProposalService:
    def __init__(self, db, audit=None):
        self.db = db
        self.repo = AgentActionProposalRepository(db)
        self.audit = audit

    # ------------------------------------------------------------------ 创建

    async def create_proposal(
        self,
        user: User,
        *,
        skill: str,
        risk: str,
        input_payload: dict,
        idempotency_key: str,
        preview_diff: Optional[dict] = None,
        impact_scope: Optional[dict] = None,
        expires_in_minutes: Optional[int] = None,
    ) -> tuple[AgentActionProposal, bool]:
        """创建待审批提案（幂等）：同 (user_id, idempotency_key) 已存在则原样返回。

        返回 (proposal, created)。不执行 Skill、不写入任何业务表。
        """
        skill = (skill or "").strip()
        if not skill:
            raise ValueError("skill 不能为空")
        if risk not in PROPOSAL_RISKS:
            raise ValueError(
                f"不支持的提案风险级别: {risk}（应为 {sorted(PROPOSAL_RISKS)} 之一）"
            )
        if not isinstance(input_payload, dict):
            raise ValueError("input_payload 必须为 JSON 对象")
        key = (idempotency_key or "").strip()
        if not key:
            raise ValueError("idempotency_key 不能为空")
        minutes = (
            _DEFAULT_EXPIRY_MINUTES
            if expires_in_minutes is None
            else expires_in_minutes
        )
        if minutes < 1 or minutes > 60 * 24 * 7:
            raise ValueError("expires_in_minutes 须在 1~10080 之间")

        existing = await self.repo.find_by_idempotency_key(user.id, key)
        if existing is not None:
            return existing, False

        now = now_utc()
        proposal = await self.repo.create(
            {
                "user_id": user.id,
                "skill": skill,
                "risk": risk,
                "input_payload": input_payload,
                "preview_diff": preview_diff,
                "impact_scope": impact_scope,
                "idempotency_key": key,
                "status": "pending",
                "expires_at": now + timedelta(minutes=minutes),
            }
        )
        await self.db.commit()
        return proposal, True

    # ------------------------------------------------------------------ 读取

    async def list_proposals(
        self,
        user: User,
        *,
        status: Optional[str] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[AgentActionProposal], int]:
        """我的提案列表：先惰性回收过期项再查询。"""
        if status is not None and status not in PROPOSAL_STATUSES:
            raise ValueError(f"未知的提案状态: {status}")
        await self.repo.expire_stale(user.id, now_utc())
        await self.db.commit()
        return await self.repo.list_for_user(
            user.id, status=status, skip=skip, limit=limit
        )

    async def get_proposal(self, user: User, proposal_id: int) -> AgentActionProposal:
        """提案详情（所有权校验；pending 过期时惰性转 expired）。"""
        proposal = await self._get_owned(user, proposal_id)
        if proposal.status == "pending" and proposal.expires_at <= now_utc():
            proposal.status = "expired"
            await self.db.commit()
        return proposal

    # ------------------------------------------------------------------ 审批

    async def decide_proposal(
        self, user: User, proposal_id: int, action: str
    ) -> AgentActionProposal:
        """审批决定：approve / reject（仅状态流转，**绝不执行 Skill**）。"""
        if action not in DECISION_ACTIONS:
            raise ValueError(f"未知的审批动作: {action}")
        proposal = await self._get_owned(user, proposal_id)
        if proposal.status != "pending":
            raise ValueError(
                f"当前状态 {proposal.status} 不可审批（仅 pending 可审批）"
            )
        now = now_utc()
        if proposal.expires_at <= now:
            proposal.status = "expired"
            await self.db.commit()
            raise ValueError("提案已过期")
        proposal.status = DECISION_ACTIONS[action]
        proposal.decided_at = now
        await self.db.commit()
        return proposal

    # ------------------------------------------------------------------ 内部

    async def _get_owned(self, user: User, proposal_id: int) -> AgentActionProposal:
        proposal = await self.repo.get_by_id(proposal_id)
        if proposal is None:
            raise NotFoundException(
                message="提案不存在",
                resource_type="agent_action_proposal",
                resource_id=str(proposal_id),
            )
        if proposal.user_id != user.id:
            raise AuthorizationException(message="无权操作他人的提案")
        return proposal
