"""Offline checks for the resource upload route and its pending submission."""

from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import UploadFile

from app.api.v1.tools import resource
from app.core.exceptions import ValidationException
from app.services.resource_service import ResourceService


@pytest.fixture
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(resource, "_RESOURCE_FILES_DIR", tmp_path)
    return tmp_path


def make_service():
    async def insert(payload):
        now = datetime.now(timezone.utc)
        return SimpleNamespace(
            **payload, id=42, view_count=0, like_count=0, created_at=now, updated_at=now
        )

    service = ResourceService(AsyncMock())
    service.repo.create = AsyncMock(side_effect=insert)
    return service


async def send(service, name="demo.pdf", data=b"demo"):
    return await resource.upload_resource(
        file=UploadFile(filename=name, file=BytesIO(data)),
        current_user=SimpleNamespace(id=3),
        service=service,
    )


async def test_legacy_file_creates_one_pending_record(storage):
    service = make_service()
    result = await send(service)
    assert result["id"] == 42 and result["status"] == "pending"
    assert result["title"] == "demo"
    service.repo.create.assert_awaited_once()
    service.db.commit.assert_awaited_once()
    assert [p.read_bytes() for p in storage.iterdir()] == [b"demo"]


@pytest.mark.parametrize("name,data", [("demo.jpg", b"x"), ("empty.md", b"")])
async def test_reject_before_writing(storage, name, data):
    service = make_service()
    with pytest.raises(ValidationException):
        await send(service, name, data)
    assert not list(storage.iterdir())
    service.repo.create.assert_not_called()


async def test_storage_is_unchanged_on_commit_error(storage):
    service = make_service()
    service.db.commit.side_effect = RuntimeError("db error")
    (storage / "demo.pdf").write_bytes(b"original")
    with pytest.raises(RuntimeError, match="db error"):
        await send(service)
    assert [(p.name, p.read_bytes()) for p in storage.iterdir()] == [
        ("demo.pdf", b"original")
    ]


async def test_duplicate_names_do_not_overwrite(storage):
    service = make_service()
    first = await send(service, "course.PDF", b"first")
    second = await send(service, "course.PDF", b"second")
    assert first["url"] == second["url"] == "/api/v1/tools/resources/42/file"  # mock id
    assert sorted(p.read_bytes() for p in storage.iterdir()) == [b"first", b"second"]


async def test_size_bound_is_inclusive(storage, monkeypatch):
    monkeypatch.setattr(resource, "RESOURCE_FILE_MAX_SIZE", 4)
    service = make_service()
    await send(service, data=b"1234")
    with pytest.raises(ValidationException):
        await send(service, data=b"12345")
    service.repo.create.assert_awaited_once()
    assert [p.read_bytes() for p in storage.iterdir()] == [b"1234"]


@pytest.mark.integration
async def test_multipart_submission_and_review(
    storage, integration_db_ready, admin_user
):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy import delete, select

    from app.database import get_session
    from app.models.resource import Resource

    app = FastAPI()
    app.include_router(resource.router)
    app.dependency_overrides[resource.get_current_active_user] = (
        lambda: SimpleNamespace(id=admin_user)
    )
    async with get_session() as db:
        service = ResourceService(db)
        app.dependency_overrides[resource.get_resource_service] = lambda: service
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/resources/upload",
                    files={"file": ("lesson.pdf", b"demo")},
                    data={
                        "title": "Lecture",
                        "description": "Notes",
                        "resource_type": "book",
                        "tech_tags": ["React", "TS"],
                    },
                )
                assert response.status_code == 201, response.text
                rows = (
                    await db.scalars(
                        select(Resource).where(Resource.submitted_by == admin_user)
                    )
                ).all()
                assert len(rows) == 1
                row = rows[0]
                assert row.id == response.json()["id"] and row.status == "pending"
                with pytest.raises(resource.AuthorizationException):
                    await resource.download_resource(row.id, service)
                assert row.title == "Lecture" and row.description == "Notes"
                assert row.resource_type == "book" and row.tech_tags == ["React", "TS"]
                assert (
                    response.json()["url"] == f"/api/v1/tools/resources/{row.id}/file"
                )
                with pytest.raises(resource.AuthorizationException):
                    await resource.resource_file(row.id, service)
                await service.review_resource(admin_user, row.id, True, None)
                result = await resource.download_resource(row.id, service)
                assert result == {"url": response.json()["url"]}
                download = await client.get(f"/resources/{row.id}/file")
                assert download.content == b"demo"
                assert download.headers["cache-control"] == "no-store"
                assert "attachment" in download.headers["content-disposition"]
                await service.review_resource(admin_user, row.id, False, "withdraw")
                with pytest.raises(resource.AuthorizationException):
                    await resource.resource_file(row.id, service)
        finally:
            await db.execute(
                delete(Resource).where(Resource.submitted_by == admin_user)
            )
            await db.commit()


async def test_no_storage_reference_by_other_routes(storage):
    service = make_service()
    key = "resource-upload:" + "a" * 32 + ".pdf"
    body = resource.ResourceInput(title="test", url="https://example.org", file_url=key)
    with pytest.raises(ValidationException):
        await resource.submit_resource(body, service, SimpleNamespace(id=3))
    service.repo.create.assert_not_called()
    for value in [key, "resource-upload:../demo.pdf", "https://example.org/demo.pdf"]:
        service.get_resource = AsyncMock(
            return_value=SimpleNamespace(status="approved", file_url=value)
        )
        with pytest.raises(resource.HTTPException) as error:
            await resource.resource_file(1, service)
        assert error.value.status_code == 404
