"""资源 API：上传 / 审核 / 浏览 / 搜索。

TOOLS-GOV Slice C（2026-09-14）：解除模块级 mypy 忽略指令，路由对齐 service
真实实现——审核改调 ``review_resource``（原 approve_resource/reject_resource 不
存在，必 500）；上传修复 filename 为 None 的崩溃并接通 ``create_resource``（原
register_upload 不存在）；下载接通真实 ``file_url``（原 get_download_url 不存
在）；评分端点因模型无存储列显式降级为 501（待立项）；补齐普通用户提交资源
路由 ``POST /resources``（前端提交表单此前无后端落点）。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Any, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, UploadFile, HTTPException
from fastapi.responses import FileResponse

from app.core.exceptions import AuthorizationException, ValidationException
from app.dependencies import get_current_active_user, get_optional_current_user
from app.dependencies_services import get_resource_service
from app.middleware.rbac import require_permission
from app.models.user import User
from app.schemas.pagination import PaginatedResponse, PaginationParams
from app.schemas.tools import RESOURCE_TYPES, ResourceInput, ResourceOut
from app.services.resource_service import ResourceService
from app.utils.z_upload import UploadTooLarge, read_limited

router = APIRouter()

RESOURCE_FILE_MAX_SIZE = 50 * 1024 * 1024  # 50MB
_RESOURCE_FILES_DIR = Path("uploads/resources")
_RESOURCE_FILES_DIR.mkdir(parents=True, exist_ok=True)
_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,200}$")
_ALLOWED_EXTS = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".zip", ".md"}


_STORAGE_PREFIX = "resource-upload:"


def _file_url(resource) -> str:
    return f"/api/v1/tools/resources/{resource.id}/file"


def _resource_out(resource) -> dict:
    result = ResourceOut.model_validate(resource).model_dump()
    if (resource.file_url or "").startswith(_STORAGE_PREFIX):
        result["file_url"] = _file_url(resource)
        if resource.url == resource.file_url:
            result["url"] = result["file_url"]
    return result


def _check_external(body: ResourceInput) -> None:
    if any(
        value.startswith(_STORAGE_PREFIX) for value in (body.url, body.file_url or "")
    ):
        raise ValidationException(message="文件标识仅允许由上传接口生成")


@router.get("/resources", response_model=PaginatedResponse[dict])
async def list_resources(
    pagination: PaginationParams = Depends(),
    tag: Optional[str] = None,
    service: ResourceService = Depends(get_resource_service),
) -> Any:
    # A03 修复：公开列表固定只出「已审核通过」资源。
    # 旧实现 status=None 直接透传 repo（无条件查询），匿名即可读到 pending/rejected 内容。
    # 作者/管理员的待审预览走独立入口 GET /resources/mine（需登录）。
    items, total = await service.list_resources(
        status="approved",
        tag=tag,
        skip=pagination.skip,
        limit=pagination.limit,
    )
    return PaginatedResponse(
        items=[_resource_out(r) for r in items],
        total=total,
        skip=pagination.skip,
        limit=pagination.limit,
    )


@router.get("/resources/{resource_id}")
async def get_resource(
    resource_id: int,
    service: ResourceService = Depends(get_resource_service),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> Any:
    """资源详情：默认只开放已审核通过；作者本人或持管理权限者可预览任意状态。"""
    resource = await service.get_resource(resource_id)
    if resource.status != "approved":
        is_owner = current_user is not None and resource.submitted_by == current_user.id
        is_manager = current_user is not None and (
            current_user.is_superuser
            or any(r.name == "admin" for r in getattr(current_user, "roles", []) or [])
        )
        if not (is_owner or is_manager):
            raise AuthorizationException(message="资源未通过审核，暂不可见")
    return _resource_out(resource)


@router.post("/resources", response_model=dict, status_code=201)
async def submit_resource(
    body: ResourceInput,
    service: ResourceService = Depends(get_resource_service),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """普通用户提交资源（入待审核池，由管理员审核）。"""
    _check_external(body)
    return _resource_out(await service.create_resource(current_user.id, body))


@router.get("/resources/{resource_id}/download")
async def download_resource(
    resource_id: int,
    service: ResourceService = Depends(get_resource_service),
) -> Any:
    """返回资源文件地址（仅审核通过且带文件的资源对外开放）。"""
    resource = await service.get_resource(resource_id)
    if resource.status != "approved":
        raise AuthorizationException(message="资源未通过审核，暂不可下载")
    if not resource.file_url:
        raise ValidationException(message="该资源没有可下载文件")
    if resource.file_url.startswith(_STORAGE_PREFIX):
        return {"url": _file_url(resource)}
    return {"url": resource.file_url}


@router.get(
    "/resources/{resource_id}/file",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            }
        },
        403: {"description": "未通过审核"},
        404: {"description": "文件不存在"},
    },
)
async def resource_file(
    resource_id: int, service: ResourceService = Depends(get_resource_service)
) -> FileResponse:
    """每次下载重新检查审核状态。只读取上传接口生成的本地文件。"""
    resource = await service.get_resource(resource_id)
    if resource.status != "approved":
        raise AuthorizationException(message="资源未通过审核，暂不可下载")
    key = resource.file_url or ""
    name = key.removeprefix(_STORAGE_PREFIX)
    if (
        key == name
        or not re.fullmatch(r"[a-f0-9]{32}\.[a-z]+", name)
        or Path(name).suffix not in _ALLOWED_EXTS
    ):
        raise HTTPException(404, "文件不存在")
    path = _RESOURCE_FILES_DIR / name
    if path.is_symlink() or not path.is_file():
        raise HTTPException(404, "文件不存在")
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=f"resource-{resource_id}{path.suffix}",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


# 注：原 POST /resources/{resource_id}/rate 评分端点已于 2026-09-14 删除
# （Resource 模型无评分存储、service 无实现、前端无消费方，此前必 500/501）。
# 评分功能如立项将整包设计（ratings 表 + 迁移 + 聚合 + 前端），见根仓待办 P2-5。


# ------------------------------------------------------------------ 上传


@router.post("/resources/upload", response_model=dict, status_code=201)
async def upload_resource(
    file: UploadFile = File(...),
    title: Annotated[Optional[str], Form(max_length=200)] = None,
    description: Annotated[Optional[str], Form(max_length=5000)] = None,
    resource_type: Annotated[str, Form()] = "other",
    tech_tags: Annotated[Optional[list[str]], Form()] = None,
    service: ResourceService = Depends(get_resource_service),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """上传文件并创建一条待审核资源。可附标题、介绍、分类和重复的技术标签。"""
    filename = file.filename or ""
    if not filename:
        raise ValidationException(message="缺少文件名")
    ext = Path(filename).suffix.lower()
    if ext not in _ALLOWED_EXTS:
        raise ValidationException(message="不支持的文件类型")
    if not _FILENAME_RE.fullmatch(filename):
        raise ValidationException(message="文件名非法")

    stored = _RESOURCE_FILES_DIR / f"{uuid4().hex}{ext}"
    if resource_type not in RESOURCE_TYPES:
        raise ValidationException(message="资源类型无效")
    key = _STORAGE_PREFIX + stored.name
    body = ResourceInput(
        title=(title or "").strip() or Path(filename).stem,
        url=key,
        description=description or f"上传文件 {filename}",
        resource_type=resource_type,
        tech_tags=tech_tags or [],
        file_url=key,
    )
    try:
        raw = await read_limited(file.read, RESOURCE_FILE_MAX_SIZE)
    except UploadTooLarge as exc:
        raise ValidationException(message="文件超过 50MB 上限") from exc
    if not raw:
        raise ValidationException(message="文件不能为空")

    # 只清理本次独占创建的文件，同名上传互不覆盖。
    target = stored.open("xb")
    try:
        with target:
            target.write(raw)
        resource = await service.create_resource(current_user.id, body)
    except BaseException:
        stored.unlink(missing_ok=True)
        raise
    return _resource_out(resource)


# ------------------------------------------------------------------ 管理 / 审核


@router.get("/admin/resources")
async def admin_list_resources(
    status: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    service: ResourceService = Depends(get_resource_service),
    current_user: User = Depends(require_permission("resource", "read")),
) -> Any:
    items, total = await service.list_resources(status=status, skip=skip, limit=limit)
    return {"items": [_resource_out(r) for r in items], "total": total}


@router.post("/admin/resources", response_model=dict, status_code=201)
async def create_resource(
    body: ResourceInput,
    service: ResourceService = Depends(get_resource_service),
    current_user: User = Depends(require_permission("resource", "create")),
) -> Any:
    _check_external(body)
    return _resource_out(await service.create_resource(current_user.id, body))


@router.put("/admin/resources/{resource_id}", response_model=dict)
async def update_resource(
    resource_id: int,
    body: ResourceInput,
    service: ResourceService = Depends(get_resource_service),
    current_user: User = Depends(require_permission("resource", "update")),
) -> Any:
    _check_external(body)
    return _resource_out(await service.update_resource(resource_id, body))


@router.delete("/admin/resources/{resource_id}")
async def delete_resource(
    resource_id: int,
    service: ResourceService = Depends(get_resource_service),
    current_user: User = Depends(require_permission("resource", "delete")),
) -> Any:
    await service.delete_resource(resource_id)
    return {"ok": True}


@router.post("/admin/resources/{resource_id}/approve", response_model=dict)
async def approve_resource(
    resource_id: int,
    service: ResourceService = Depends(get_resource_service),
    current_user: User = Depends(require_permission("resource", "approve")),
) -> Any:
    return _resource_out(
        await service.review_resource(current_user.id, resource_id, True, None)
    )


@router.post("/admin/resources/{resource_id}/reject", response_model=dict)
async def reject_resource(
    resource_id: int,
    reason: Optional[str] = None,
    service: ResourceService = Depends(get_resource_service),
    current_user: User = Depends(require_permission("resource", "reject")),
) -> Any:
    return _resource_out(
        await service.review_resource(current_user.id, resource_id, False, reason)
    )


@router.get("/admin/resources/pending")
async def pending_resources(
    skip: int = 0,
    limit: int = 50,
    service: ResourceService = Depends(get_resource_service),
    current_user: User = Depends(require_permission("resource", "read")),
) -> Any:
    items, total = await service.list_resources(
        status="pending", skip=skip, limit=limit
    )
    return {"items": [_resource_out(r) for r in items], "total": total}
