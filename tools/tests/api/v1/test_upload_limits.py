"""Exercise upload bounds without contacting a database or writing user files."""

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import Request, UploadFile

from app.api.v1 import community, profile
from app.core.exceptions import ValidationException
from app.services.user.profile_service import ProfileService


@pytest.mark.parametrize("route", ["avatar", "community"])
async def test_oversize_stops_at_first_extra_byte(route, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    limit = (
        profile.AVATAR_MAX_SIZE
        if route == "avatar"
        else community.COMMUNITY_IMAGE_MAX_SIZE
    )
    stream = BytesIO(b"x" * (limit + 32))
    upload = UploadFile(file=stream, filename="x.png", size=1)
    user = SimpleNamespace(id=1)
    with pytest.raises(ValidationException) as error:
        if route == "avatar":
            request = Request({"type": "http", "headers": []})
            await profile.upload_avatar(
                request, upload, ProfileService(AsyncMock()), user
            )
        else:
            await community.upload_community_image(upload, user)
    assert error.value.error_code == "FILE_TOO_LARGE"
    assert stream.tell() == limit + 1
    assert not list(tmp_path.iterdir())


async def test_community_short_reads_preserve_image_at_limit(monkeypatch, tmp_path):
    from starlette.datastructures import Headers

    data = b"GIF89a" + bytes(16)
    stream = BytesIO(data)
    monkeypatch.setattr(community, "COMMUNITY_IMAGE_MAX_SIZE", len(data))
    monkeypatch.setattr(community, "_IMAGES_DIR", tmp_path)
    upload = UploadFile(
        file=stream, filename="x.gif", headers=Headers({"content-type": "image/gif"})
    )

    async def read_part(size):
        return stream.read(min(size, 7))

    monkeypatch.setattr(upload, "read", read_part)
    result = await community.upload_community_image(upload, SimpleNamespace(id=1))
    assert (tmp_path / result["url"].split("/")[-1]).read_bytes() == data


async def test_avatar_passes_original_content_and_metadata():
    from starlette.datastructures import Headers

    data = b"GIF89a" + bytes(16)
    service = AsyncMock()
    request = Request({"type": "http", "headers": []})
    upload = UploadFile(
        file=BytesIO(data),
        filename="pic.gif",
        headers=Headers({"content-type": "image/gif"}),
    )
    await profile.upload_avatar(request, upload, service, SimpleNamespace(id=1))
    assert service.save_uploaded_avatar.await_args.args == (
        1,
        data,
        "image/gif",
        "pic.gif",
    )
