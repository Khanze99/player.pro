"""Avatar files up to 5 MiB need multipart headroom at the reverse proxy."""

import io
import random
import re
from pathlib import Path

import pytest
from PIL import Image

from app.config import settings
from tests.conftest import register_user

ROOT = Path(__file__).resolve().parents[2]


def location_block(config: str, location: str) -> str:
    match = re.search(r"location\s+" + re.escape(location) + r"\s*\{([^{}]*)\}", config)
    assert match is not None, f"Missing location: {location}"
    return match.group(1)


@pytest.mark.parametrize("filename", ["playerpro.conf", "templates/playerpro-tls.conf"])
def test_avatar_proxy_has_multipart_headroom_without_raising_other_limits(filename):
    config = (ROOT / "infra/nginx" / filename).read_text()
    avatar = location_block(config, "= /api/v1/users/me/avatar")
    assert "proxy_pass $api;" in avatar
    limit = re.search(r"client_max_body_size\s+(\d+)m;", avatar)
    assert limit is not None
    assert settings.avatar_max_upload_bytes + 64 * 1024 <= int(limit.group(1)) * 1024 * 1024
    assert "client_max_body_size 2m;" in location_block(config, "/api/")
    assert "client_max_body_size 16k;" in location_block(config, "/api/v1/leads")


async def test_avatar_accepts_actual_image_larger_than_two_megabytes(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "media_dir", str(tmp_path))
    image = Image.frombytes("RGB", (1024, 1024), random.Random(42).randbytes(1024 * 1024 * 3))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    raw = buffer.getvalue()
    assert 2 * 1024 * 1024 < len(raw) < settings.avatar_max_upload_bytes
    user = await register_user(client, "avatar-limit@example.com")
    response = await client.put(
        "/api/v1/users/me/avatar",
        files={"file": ("noise.png", raw, "image/png")},
        headers=user["headers"],
    )
    assert response.status_code == 200, response.text
    downloaded = await client.get(response.json()["avatar_url"], headers=user["headers"])
    assert downloaded.status_code == 200
    with Image.open(io.BytesIO(downloaded.content)) as avatar:
        assert avatar.format == "WEBP"
        assert avatar.size == (512, 512)


async def test_avatar_still_rejects_file_above_five_megabytes(client):
    user = await register_user(client, "avatar-oversize@example.com")
    response = await client.put(
        "/api/v1/users/me/avatar",
        files={"file": ("oversize.png", b"x" * (settings.avatar_max_upload_bytes + 1), "image/png")},
        headers=user["headers"],
    )
    assert response.status_code == 413
