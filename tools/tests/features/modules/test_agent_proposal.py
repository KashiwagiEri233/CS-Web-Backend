"""AG-P5-02 行动提案服务单元测试（内存假仓储，无需 PostgreSQL）。

覆盖：创建校验与幂等、过期惰性回收、审批状态机、所有权与不存在错误。
同时断言提案服务只读写提案集合本身（不调用任何业务 handler）。
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.core.exceptions import AuthorizationException, NotFoundException
from app.core.timezone import now_utc
from app.models.agent_proposal import AgentActionProposal
from app.services.agent_proposal_service import AgentActionProposalService


class _FakeDB:
    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class _FakeRepo:
    def __init__(self) -> None:
        self.store: dict[int, AgentActionProposal] = {}
        self._next_id = 1

    async def get_by_id(self, proposal_id: int):
        return self.store.get(proposal_id)

    async def find_by_idempotency_key(self, user_id: int, key: str):
        for p in self.store.values():
            if p.user_id == user_id and p.idempotency_key == key:
                return p
        return None

    async def create(self, data: dict):
        now = now_utc()
        obj = AgentActionProposal(**data)
        obj.id = self._next_id
        obj.created_at = now
        obj.updated_at = now
        self._next_id += 1
        self.store[obj.id] = obj
        return obj

    async def list_for_user(self, user_id: int, *, status=None, skip=0, limit=50):
        rows = [p for p in self.store.values() if p.user_id == user_id]
        if status is not None:
            rows = [p for p in rows if p.status == status]
        rows.sort(key=lambda p: p.id, reverse=True)
        return rows[skip : skip + limit], len(rows)

    async def expire_stale(self, user_id: int, now) -> int:
        count = 0
        for p in self.store.values():
            if p.user_id == user_id and p.status == "pending" and p.expires_at <= now:
                p.status = "expired"
                count += 1
        return count


def _make_service():
    db = _FakeDB()
    svc = AgentActionProposalService(db)
    svc.repo = _FakeRepo()
    return svc, db


USER = SimpleNamespace(id=1)
OTHER = SimpleNamespace(id=2)


def _payload(**overrides):
    data = {
        "skill": "create_learning_task",
        "risk": "personal-write",
        "input_payload": {"title": "复习动态规划"},
        "preview_diff": {"op": "create", "table": "tasks"},
        "impact_scope": {"resource": "tasks", "count": 1},
        "idempotency_key": "task:dp:2026-12-18",
    }
    data.update(overrides)
    return data


@pytest.mark.asyncio
async def test_create_proposal_saves_fields_and_is_idempotent():
    svc, db = _make_service()
    first, created = await svc.create_proposal(USER, **_payload())
    assert created is True
    assert first.status == "pending"
    assert first.user_id == 1
    assert first.input_payload == {"title": "复习动态规划"}
    assert first.preview_diff == {"op": "create", "table": "tasks"}
    assert first.impact_scope == {"resource": "tasks", "count": 1}
    assert first.expires_at > now_utc()
    assert db.commits == 1

    second, created_again = await svc.create_proposal(USER, **_payload())
    assert created_again is False
    assert second is first
    assert len(svc.repo.store) == 1
    assert db.commits == 1


@pytest.mark.asyncio
async def test_create_proposal_rejects_read_risk_and_bad_inputs():
    svc, _ = _make_service()
    with pytest.raises(ValueError, match="风险级别"):
        await svc.create_proposal(USER, **_payload(risk="read"))
    with pytest.raises(ValueError, match="风险级别"):
        await svc.create_proposal(USER, **_payload(risk="bogus"))
    with pytest.raises(ValueError, match="skill"):
        await svc.create_proposal(USER, **_payload(skill="   "))
    with pytest.raises(ValueError, match="idempotency_key"):
        await svc.create_proposal(USER, **_payload(idempotency_key="  "))
    with pytest.raises(ValueError, match="expires_in_minutes"):
        await svc.create_proposal(USER, **_payload(expires_in_minutes=0))
    assert svc.repo.store == {}


@pytest.mark.asyncio
async def test_decide_approve_and_reject_are_terminal():
    svc, _ = _make_service()
    p1, _ = await svc.create_proposal(USER, **_payload(idempotency_key="k1"))
    p2, _ = await svc.create_proposal(USER, **_payload(idempotency_key="k2"))

    approved = await svc.decide_proposal(USER, p1.id, "approve")
    assert approved.status == "approved"
    assert approved.decided_at is not None
    with pytest.raises(ValueError, match="不可审批"):
        await svc.decide_proposal(USER, p1.id, "reject")

    rejected = await svc.decide_proposal(USER, p2.id, "reject")
    assert rejected.status == "rejected"
    with pytest.raises(ValueError, match="审批动作"):
        await svc.decide_proposal(USER, p1.id, "execute")


@pytest.mark.asyncio
async def test_expired_proposal_cannot_be_decided_and_is_lazily_recycled():
    svc, _ = _make_service()
    proposal, _ = await svc.create_proposal(USER, **_payload())
    proposal.expires_at = now_utc() - timedelta(minutes=1)

    with pytest.raises(ValueError, match="已过期"):
        await svc.decide_proposal(USER, proposal.id, "approve")
    assert proposal.status == "expired"

    # 列表读取同样惰性回收过期项
    p2, _ = await svc.create_proposal(USER, **_payload(idempotency_key="k-expired"))
    p2.expires_at = now_utc() - timedelta(minutes=1)
    items, total = await svc.list_proposals(USER, status="pending")
    assert total == 0
    assert all(x.status != "pending" for x in items)

    detail = await svc.get_proposal(USER, proposal.id)
    assert detail.status == "expired"


@pytest.mark.asyncio
async def test_ownership_and_not_found_errors():
    svc, _ = _make_service()
    proposal, _ = await svc.create_proposal(USER, **_payload())

    with pytest.raises(AuthorizationException):
        await svc.get_proposal(OTHER, proposal.id)
    with pytest.raises(AuthorizationException):
        await svc.decide_proposal(OTHER, proposal.id, "approve")
    with pytest.raises(NotFoundException):
        await svc.get_proposal(USER, 9999)
    with pytest.raises(NotFoundException):
        await svc.decide_proposal(USER, 9999, "reject")


@pytest.mark.asyncio
async def test_list_proposals_filters_by_status_and_rejects_unknown():
    svc, _ = _make_service()
    p1, _ = await svc.create_proposal(USER, **_payload(idempotency_key="k1"))
    await svc.decide_proposal(USER, p1.id, "approve")
    await svc.create_proposal(USER, **_payload(idempotency_key="k2"))
    await svc.create_proposal(OTHER, **_payload(idempotency_key="k3"))

    pending, total = await svc.list_proposals(USER, status="pending")
    assert total == 1 and pending[0].user_id == 1
    approved, total = await svc.list_proposals(USER, status="approved")
    assert total == 1 and approved[0].id == p1.id
    with pytest.raises(ValueError, match="未知的提案状态"):
        await svc.list_proposals(USER, status="bogus")
