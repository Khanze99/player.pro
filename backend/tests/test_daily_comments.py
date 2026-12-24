import uuid

from sqlalchemy import delete

from app.models.enums import TeamRole
from app.models.team import Team, TeamMembership
from app.models.user import User
from tests.test_authz import build_org


async def test_daily_comments(client, db):
    org = await build_org(client)
    coach = await db.get(User, uuid.UUID(org["coach"]["user_id"]))
    coach.first_name, coach.last_name = "Иван", "Петров"
    await db.commit()
    athlete = org["athlete1"]["user_id"]
    base = f"/api/v1/dashboard/teams/{org['team_id']}"
    url = f"{base}/athletes/{athlete}/comments/2025-01-02"

    async def comments(role, day="2025-01-02"):
        res = await client.get(f"{base}/squad-status?day={day}", headers=org[role]["headers"])
        assert res.status_code == 200
        players = {p["athlete_id"]: p["daily_comments"] for p in res.json()["players"]}
        assert not players[org["athlete2"]["user_id"]]
        return players[athlete]

    async def put(role, text, path=url, **kwargs):
        return (
            await client.put(path, headers=org[role]["headers"], json={"text": text, **kwargs})
        ).status_code

    assert await comments("coach") == []
    assert await put("coach", "  бег  ") == 204
    assert await put("medic", "отдых") == 204
    assert {c["text"]: c["mine"] for c in await comments("coach")} == {"бег": True, "отдых": False}
    by_text = {c["text"]: c for c in await comments("medic")}
    assert by_text["бег"]["author"] == "Иван Петров"
    assert by_text["бег"]["author_role"] == "coach"
    assert by_text["отдых"]["author_role"] == "medic"
    assert await comments("coach", "2025-01-01") == []
    await db.execute(
        delete(TeamMembership).where(TeamMembership.user_id == uuid.UUID(org["admin"]["user_id"]))
    )
    await db.commit()
    assert await comments("admin") is None
    for role in ("admin", "athlete1", "athlete2", "outsider"):
        assert await put(role, "x") == 403
    assert await put("coach", "x", author_id=org["medic"]["user_id"]) == 422
    assert await put("coach", "x" * 501) == 422
    assert await put("coach", "x", url.replace("2025", "2099")) == 422
    assert await put("coach", "x", url.replace(athlete, org["medic"]["user_id"])) == 403
    assert await put("coach", "плавание") == 204
    assert {c["text"]: c["mine"] for c in await comments("medic")} == {"плавание": False, "отдых": True}
    assert await put("coach", "  ") == 204
    assert [c["text"] for c in await comments("medic")] == ["отдых"]


async def test_daily_comments_scoped_to_team(client, db):
    org = await build_org(client)
    first = await db.get(Team, uuid.UUID(org["team_id"]))
    second = Team(name="Вторая", org_id=first.org_id)
    db.add(second)
    await db.flush()
    for member, role in (("coach", TeamRole.fitness_coach), ("athlete1", TeamRole.athlete)):
        db.add(TeamMembership(user_id=uuid.UUID(org[member]["user_id"]), team_id=second.id, team_role=role))
    second_id = second.id
    await db.commit()
    base = f"/api/v1/dashboard/teams/{second_id}"
    url = f"{base}/athletes/{org['athlete1']['user_id']}/comments/2025-01-02"
    assert (await client.put(url, headers=org["medic"]["headers"], json={"text": "x"})).status_code == 403
    coach = org["coach"]["headers"]
    assert (await client.put(url, headers=coach, json={"text": "x"})).status_code == 204
    for team_id, expected in ((second_id, ["x"]), (org["team_id"], [])):
        response = await client.get(
            f"/api/v1/dashboard/teams/{team_id}/squad-status?day=2025-01-02", headers=coach
        )
        comments = [c for p in response.json()["players"] for c in p["daily_comments"]]
        assert [c["text"] for c in comments] == expected
        if expected:
            assert comments[0]["author_role"] == "fitness_coach"
