"""Agent 行动提案 API（AG-P5-02）：创建、列表、详情与审批决定。"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query

from app.dependencies import get_current_active_user
from app.dependencies_services import get_agent_action_proposal_service
from app.models.user import User
from app.schemas.agent_proposal import (
    AgentActionProposalOut,
    AgentProposalCreateIn,
    AgentProposalDecisionIn,
)
from app.schemas.pagination import PaginationParams
from app.services.agent_proposal_service import AgentActionProposalService

router = APIRouter()


@router.get("", response_model=list[AgentActionProposalOut])
async def list_proposals(
    service: AgentActionProposalService = Depends(get_agent_action_proposal_service),
    current_user: User = Depends(get_current_active_user),
    status: Optional[str] = Query(default=None, description="按状态过滤"),
    pagination: PaginationParams = Depends(),
) -> Any:
    """我的行动提案列表（读取时惰性回收过期项）。"""
    items, _total = await service.list_proposals(
        current_user,
        status=status,
        skip=pagination.skip,
        limit=pagination.limit,
    )
    return items


@router.post("", response_model=AgentActionProposalOut, status_code=201)
async def create_proposal(
    body: AgentProposalCreateIn,
    service: AgentActionProposalService = Depends(get_agent_action_proposal_service),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """创建待审批提案（幂等，不产生业务副作用）。"""
    proposal, _created = await service.create_proposal(
        current_user,
        skill=body.skill,
        risk=body.risk,
        input_payload=body.input_payload,
        preview_diff=body.preview_diff,
        impact_scope=body.impact_scope,
        idempotency_key=body.idempotency_key,
        expires_in_minutes=body.expires_in_minutes,
    )
    return proposal


@router.get("/{proposal_id}", response_model=AgentActionProposalOut)
async def get_proposal(
    proposal_id: int,
    service: AgentActionProposalService = Depends(get_agent_action_proposal_service),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """提案详情（所有权校验）。"""
    return await service.get_proposal(current_user, proposal_id)


@router.patch("/{proposal_id}/decision", response_model=AgentActionProposalOut)
async def decide_proposal(
    proposal_id: int,
    body: AgentProposalDecisionIn,
    service: AgentActionProposalService = Depends(get_agent_action_proposal_service),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """审批决定：approve / reject（仅状态流转，不执行 Skill）。"""
    return await service.decide_proposal(current_user, proposal_id, body.action)
