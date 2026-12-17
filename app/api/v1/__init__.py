from fastapi import APIRouter

from app.api.v1 import (
    agent_briefing,
    agent_inbox,
    agent_proposals,
    agent_weekly_review,
    agent_rules,
    admin_community,
    admin_events,
    admin_roles,
    admin_users,
    announcements,
    audit,
    auth,
    auxilio,
    community,
    events,
    exceptions,
    join,
    notifications,
    password_resets,
    profile,
    rbac,
    search,
    tools,
    users,
    workbench,
)
from app.core.config import settings

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["认证"])
api_router.include_router(
    agent_inbox.router, prefix="/agent-inbox", tags=["Agent建议收件箱"]
)
api_router.include_router(
    agent_rules.router, prefix="/agent-rules", tags=["Agent自动化规则"]
)
api_router.include_router(
    agent_briefing.router, prefix="/agent-briefing", tags=["Agent每日简报"]
)
api_router.include_router(
    agent_weekly_review.router, prefix="/agent-weekly-review", tags=["Agent每周复盘"]
)
api_router.include_router(
    agent_proposals.router, prefix="/agent-proposals", tags=["Agent行动提案"]
)
api_router.include_router(profile.router, tags=["个人资料"])
api_router.include_router(users.router, prefix="/users", tags=["用户管理"])
api_router.include_router(rbac.router, prefix="/rbac", tags=["RBAC权限管理"])
api_router.include_router(exceptions.router, prefix="/exceptions", tags=["异常管理"])
api_router.include_router(audit.router, prefix="/audit", tags=["审计日志"])
api_router.include_router(
    password_resets.router, prefix="/admin/password-resets", tags=["密码重置审批"]
)
api_router.include_router(announcements.router, prefix="/announcements", tags=["公告"])
api_router.include_router(notifications.router, prefix="/notifications", tags=["通知"])
api_router.include_router(join.router, prefix="/join", tags=["入社申请"])
api_router.include_router(
    admin_users.router, prefix="/admin/users", tags=["管理员-用户管理"]
)
api_router.include_router(admin_roles.router, prefix="/admin", tags=["管理员-角色权限"])
api_router.include_router(events.router, prefix="/events", tags=["活动"])
api_router.include_router(
    admin_events.router, prefix="/admin/events", tags=["管理员-活动"]
)
api_router.include_router(community.router, prefix="/community", tags=["社区"])
api_router.include_router(
    admin_community.router, prefix="/admin/community", tags=["管理员-社区"]
)
api_router.include_router(tools.exam.router, prefix="/tools", tags=["考试"])
api_router.include_router(tools.resource.router, prefix="/tools", tags=["资源"])
api_router.include_router(tools.task.router, prefix="/tools", tags=["任务"])
api_router.include_router(tools.points.router, prefix="/tools", tags=["积分"])
api_router.include_router(auxilio.router, tags=["学习助手"])
api_router.include_router(auxilio.analysis_router, prefix="/tools", tags=["学习助手"])
api_router.include_router(
    tools.component_registry.router, prefix="/tools", tags=["组件注册表"]
)
api_router.include_router(workbench.router, tags=["工作台"])
api_router.include_router(tools.feature_visibility.router, tags=["功能模块可见性"])
api_router.include_router(search.router, prefix="/search", tags=["搜索"])

if settings.DEBUG:
    from app.api.v1 import dev_exceptions

    api_router.include_router(dev_exceptions.router, prefix="/test", tags=["异常测试"])
