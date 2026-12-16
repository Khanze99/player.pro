import io
import uuid

import pytest
from PIL import Image
from sqlalchemy import select

from app.config import settings
from app.models.audit import AuditLog
from app.models.team import TeamMembership
from app.models.user import User
from tests.test_authz import build_org
from tests.test_profile import _png


@pytest.fixture
async def squad(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "media_dir", str(tmp_path))
    return await build_org(client)


def url(squad, target="athlete1"):
    return f"/api/v1/teams/{squad['team_id']}/members/{squad[target]['user_id']}/avatar"


def photo(color="red"):
    return {"file": ("avatar.png", _png(color=color), "image/png")}


async def test_profile_squad_and_members_share_photo(client, db, squad):
    uid = squad["athlete1"]["user_id"]
    team = squad["team_id"]
    athlete = squad["athlete1"]["headers"]
    coach = squad["coach"]["headers"]
    old = await client.put("/api/v1/users/me/avatar", files=photo(), headers=athlete)
    old_url = old.json()["avatar_url"]
    assert (await client.get(old_url, headers=coach)).status_code == 200
    assert (await client.put(url(squad), files=photo("blue"), headers=coach)).status_code == 204
    new_url = (await client.get("/api/v1/auth/me", headers=athlete)).json()["avatar_url"]
    assert new_url != old_url
    assert (await client.get(new_url, headers=coach)).headers["content-type"] == "image/webp"
    assert (await client.get(new_url, headers=squad["outsider"]["headers"])).status_code == 403
    rows = (await client.get(f"/api/v1/teams/{team}/members", headers=coach)).json()
    assert next(row for row in rows if row["user_id"] == uid)["avatar_url"] == new_url
    for role in ("coach", "admin", "medic"):
        response = await client.get(
            f"/api/v1/dashboard/teams/{team}/squad-status", headers=squad[role]["headers"]
        )
        data = response.json()
        assert data["can_upload_avatars"] == (role != "medic")
        assert {p["athlete_id"]: p["avatar_url"] for p in data["players"]} == {
            uid: new_url,
            squad["athlete2"]["user_id"]: None,
        }
    log = await db.scalar(
        select(AuditLog).where(
            AuditLog.action == "profile.avatar.set", AuditLog.actor_id == uuid.UUID(squad["coach"]["user_id"])
        )
    )
    assert log.resource_id == uid
    assert (await client.delete("/api/v1/users/me/avatar", headers=athlete)).status_code == 204
    assert (await client.get(new_url, headers=coach)).status_code == 404


async def test_only_coaches_and_org_admin_can_upload(client, db, squad):
    for role in ("medic", "athlete2", "outsider"):
        response = await client.put(url(squad), files=photo(), headers=squad[role]["headers"])
        assert response.status_code == 403
    admin = squad["admin"]["headers"]
    assert (await client.put(url(squad, "medic"), files=photo(), headers=admin)).status_code == 404
    assert (await client.put(url(squad, "outsider"), files=photo(), headers=admin)).status_code == 404
    other = await build_org(client, suffix="other")
    assert (await client.put(url(other), files=photo(), headers=admin)).status_code == 403
    assert (await client.put(url(other), files=photo(), headers=squad["coach"]["headers"])).status_code == 403
    membership = await db.get(
        TeamMembership, (uuid.UUID(squad["admin"]["user_id"]), uuid.UUID(squad["team_id"]))
    )
    await db.delete(membership)
    await db.commit()
    assert (await client.put(url(squad), files=photo(), headers=admin)).status_code == 204


async def test_invalid_upload_preserves_avatar(client, db, squad, monkeypatch):
    actor = squad["coach"]["headers"]
    assert (await client.put(url(squad), files=photo(), headers=actor)).status_code == 204
    bad = {"file": ("fake.jpg", b"no", "image/jpeg")}
    assert (await client.put(url(squad), files=bad, headers=actor)).status_code == 400
    gif = io.BytesIO()
    Image.new("RGB", (16, 16)).save(gif, format="GIF")
    disguised = {"file": ("profile.png", gif.getvalue(), "image/png")}
    assert (await client.put(url(squad), files=disguised, headers=actor)).status_code == 400
    monkeypatch.setattr(settings, "avatar_max_upload_bytes", 10)
    assert (await client.put(url(squad), files=photo(), headers=actor)).status_code == 413
    assert (await db.get(User, uuid.UUID(squad["athlete1"]["user_id"]))).avatar_path


async def test_coach_cannot_edit_other_team_and_admin_cannot_read_unaffiliated_photo(client, squad):
    admin = squad["admin"]["headers"]
    second_team = await client.post("/api/v1/teams", headers=admin, json={"name": "Second team"})
    team_id = second_team.json()["id"]
    members = f"/api/v1/teams/{team_id}/members"
    uid = squad["athlete1"]["user_id"]
    added = await client.put(members, headers=admin, json={"user_id": uid, "team_role": "athlete"})
    assert added.status_code == 204
    result = await client.put(f"{members}/{uid}/avatar", headers=squad["coach"]["headers"], files=photo())
    assert result.status_code == 403
    private = await client.put("/api/v1/users/me/avatar", files=photo(), headers=squad["outsider"]["headers"])
    assert (await client.get(private.json()["avatar_url"], headers=admin)).status_code == 403
