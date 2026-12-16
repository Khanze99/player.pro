"""Birthdays: calendar rules, same-tenant recipients and real PostgreSQL dedup."""

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.config import settings
from app.core.birthdays import is_birthday_on
from app.database import AsyncSessionLocal
from app.models.enums import GlobalRole, NotificationType, TeamRole, UserStatus
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.team import Team, TeamMembership
from app.models.user import AthleteProfile, User
from app.services import dashboard_service
from app.services import notifications_service as service
from tests.test_authz import build_org

NOW = datetime(2026, 12, 14, 9, tzinfo=UTC)
DOB = date(2004, 12, 14)


@pytest.mark.parametrize(
    ("birthdate", "day", "expected"),
    [
        (None, date(2026, 12, 14), False),
        (DOB, date(2026, 12, 14), True),
        (DOB, date(2026, 12, 15), False),
        (date(2027, 12, 14), date(2026, 12, 14), False),
        (date(2004, 2, 29), date(2026, 2, 28), True),
        (date(2004, 2, 29), date(2028, 2, 28), False),
        (date(2004, 2, 29), date(2028, 2, 29), True),
        (date(2004, 2, 29), date(2026, 3, 1), False),
        (date(2004, 1, 1), date(2026, 12, 31), False),
        (date(2004, 1, 1), date(2027, 1, 1), True),
    ],
)
def test_calendar(birthdate, day, expected):
    assert is_birthday_on(birthdate, day) is expected


@pytest.fixture
async def birthday_team(db, monkeypatch):
    monkeypatch.setattr(settings, "birthday_notifications_enabled", True)
    org = Organization(name="Synthetic Birthday Club", timezone="UTC")
    other = Organization(name="Other Synthetic Club", timezone="UTC")
    db.add_all([org, other])
    await db.flush()
    team = Team(org_id=org.id, name="Birthday Team")
    db.add(team)
    await db.flush()
    users = {}
    for key, role in [
        ("head", TeamRole.head_coach),
        ("coach", TeamRole.coach),
        ("medic", TeamRole.medic),
        ("athlete", TeamRole.athlete),
        ("teammate", TeamRole.athlete),
        ("admin", None),
        ("outsider", TeamRole.coach),
    ]:
        user = User(
            org_id=other.id if key == "outsider" else org.id,
            email=f"birthday-{key}@example.test",
            first_name=key,
            status=UserStatus.active,
            global_role=GlobalRole.admin if key == "admin" else GlobalRole.player,
        )
        db.add(user)
        await db.flush()
        users[key] = user
        if role:
            # Include a deliberately inconsistent cross-tenant membership.
            db.add(TeamMembership(user_id=user.id, team_id=team.id, team_role=role))
    profile = AthleteProfile(user_id=users["athlete"].id, birthdate=DOB)
    db.add(profile)
    await db.commit()
    return org, other, team, users, profile


async def _send(db, now=NOW):
    result = await service.send_birthday_notifications(db, now)
    await db.commit()
    return result


async def _birthday_rows(db):
    return list(
        (
            await db.scalars(
                select(Notification).where(Notification.type == NotificationType.athlete_birthday)
            )
        ).all()
    )


async def test_staff_only_payload_and_multiteam_dedup(db, birthday_team):
    org, _, team, users, profile = birthday_team
    second = Team(org_id=org.id, name="Second Team")
    db.add(second)
    await db.flush()
    db.add_all(
        [
            TeamMembership(user_id=users[key].id, team_id=second.id, team_role=role)
            for key, role in [("athlete", TeamRole.athlete), ("coach", TeamRole.coach)]
        ]
    )
    await db.commit()
    assert await _send(db) == 3
    await _send(db)
    rows = await _birthday_rows(db)
    assert {row.user_id for row in rows} == {users[key].id for key in ("head", "coach", "medic")}
    assert len(rows) == 3
    assert all(row.payload == {} and row.athlete_id == users["athlete"].id for row in rows)
    assert all(str(org.id) in row.dedup_key and "2026-12-14" in row.dedup_key for row in rows)
    coach_row = next(row for row in rows if row.user_id == users["coach"].id)
    assert coach_row.team_id == min(team.id, second.id)
    page = await service.list_page(db, users["coach"].id, None, 50)
    assert len(page.items) == 1
    assert page.items[0].athlete.id == profile.user_id
    assert "birthdate" not in page.model_dump_json() and "2004" not in page.model_dump_json()
    # Correcting the year on the same day must not generate another greeting.
    profile.birthdate = date(2000, 12, 14)
    await db.commit()
    await _send(db)
    assert len(await _birthday_rows(db)) == 3


async def test_concurrent_workers_are_idempotent(db, birthday_team):
    async def worker():
        async with AsyncSessionLocal() as session:
            return await _send(session)

    await asyncio.gather(worker(), worker())
    assert len(await _birthday_rows(db)) == 3


async def test_disabled_before_nine_and_same_day_catchup(db, birthday_team, monkeypatch):
    monkeypatch.setattr(settings, "birthday_notifications_enabled", False)
    assert await _send(db) == 0
    monkeypatch.setattr(settings, "birthday_notifications_enabled", True)
    assert await _send(db, NOW - timedelta(seconds=1)) == 0
    assert await _send(db, NOW + timedelta(hours=14, minutes=59)) == 3
    assert len(await _birthday_rows(db)) == 3
    await db.execute(delete(Notification))
    await db.commit()
    assert await _send(db, NOW + timedelta(days=1)) == 0
    assert await _birthday_rows(db) == []


@pytest.mark.parametrize(
    ("timezone", "now", "birthdate", "expected"),
    [
        ("Pacific/Kiritimati", datetime(2026, 12, 31, 19, tzinfo=UTC), date(2000, 1, 1), 3),
        ("Pacific/Honolulu", datetime(2027, 1, 1, 8, tzinfo=UTC), date(2000, 12, 31), 3),
        ("Europe/Moscow", datetime(2026, 12, 14, 5, 59, tzinfo=UTC), DOB, 0),
        ("Europe/Moscow", datetime(2026, 12, 14, 6, tzinfo=UTC), DOB, 3),
        ("UTC", datetime(2027, 2, 28, 9, tzinfo=UTC), date(2004, 2, 29), 3),
    ],
)
async def test_organization_local_calendar(db, birthday_team, timezone, now, birthdate, expected):
    org, _, _, _, profile = birthday_team
    org.timezone = timezone
    profile.birthdate = birthdate
    await db.commit()
    assert await _send(db, now) == expected


@pytest.mark.parametrize("invalid", ["missing", "future", "pending", "blocked", "deleted", "foreign"])
async def test_invalid_or_inactive_athletes_are_not_notified(db, birthday_team, invalid):
    _, other, _, users, profile = birthday_team
    if invalid == "missing":
        profile.birthdate = None
    elif invalid == "future":
        profile.birthdate = date(2027, 12, 14)
    elif invalid == "foreign":
        users["athlete"].org_id = other.id
    else:
        users["athlete"].status = UserStatus(invalid)
    await db.commit()
    assert await _send(db) == 0
    assert await _birthday_rows(db) == []


@pytest.mark.parametrize(
    "lost",
    ["staff_role", "athlete_membership", "staff_org", "athlete_org", "staff_blocked", "athlete_deleted"],
)
async def test_access_revocation_applies_to_feed_count_and_read_actions(db, birthday_team, lost):
    _, other, team, users, _ = birthday_team
    await _send(db)
    coach = users["coach"].id
    target = next(row for row in await _birthday_rows(db) if row.user_id == coach)
    assert await service.unread_count(db, coach) == 1
    if lost == "staff_role":
        membership = await db.get(TeamMembership, (coach, team.id))
        membership.team_role = TeamRole.athlete
    elif lost == "athlete_membership":
        await db.execute(delete(TeamMembership).where(TeamMembership.user_id == users["athlete"].id))
    elif lost.endswith("_org"):
        users["coach" if lost == "staff_org" else "athlete"].org_id = other.id
    else:
        users["coach" if lost == "staff_blocked" else "athlete"].status = (
            UserStatus.blocked if lost == "staff_blocked" else UserStatus.deleted
        )
    await db.commit()
    assert (await service.list_page(db, coach, None, 50)).items == []
    assert await service.unread_count(db, coach) == 0
    with pytest.raises(HTTPException) as exc:
        await service.mark_read(db, coach, target.id)
    assert exc.value.status_code == 404
    await service.mark_all_read(db, coach)
    await db.refresh(target)
    assert target.read_at is None


async def test_squad_api_today_history_no_date_leak_and_existing_access(client, db):
    org = await build_org(client)
    team_id = uuid.UUID(org["team_id"])
    today = await dashboard_service.local_today(db, team_id)
    athlete_id = uuid.UUID(org["athlete1"]["user_id"])
    profile = await db.get(AthleteProfile, athlete_id)
    if profile is None:
        profile = AthleteProfile(user_id=athlete_id)
        db.add(profile)
    profile.birthdate = today.replace(year=2000)
    await db.commit()
    url = f"/api/v1/dashboard/teams/{team_id}/squad-status"
    before = (await client.get(url, headers=org["coach"]["headers"])).json()
    assert before["is_today"] is True
    flags = {p["athlete_id"]: p["is_birthday"] for p in before["players"]}
    assert flags == {org["athlete1"]["user_id"]: True, org["athlete2"]["user_id"]: False}
    assert "birthdate" not in str(before) and "2000" not in str(before)
    # A historical birthday is still represented, without a false 'today' caption.
    year_step = 4 if (today.month, today.day) == (2, 29) else 1
    historical = today.replace(year=today.year - year_step)
    response = await client.get(url, params={"day": str(historical)}, headers=org["coach"]["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["is_today"] is False
    assert (
        next(p for p in response.json()["players"] if p["athlete_id"] == str(athlete_id))["is_birthday"]
        is True
    )
    profile.birthdate = today.replace(year=today.year + year_step)
    await db.commit()
    after = (await client.get(url, headers=org["coach"]["headers"])).json()
    assert not any(p["is_birthday"] for p in after["players"])
    assert [p["athlete_id"] for p in before["players"]] == [p["athlete_id"] for p in after["players"]]
    for who in ("athlete2", "outsider"):
        assert (await client.get(url, headers=org[who]["headers"])).status_code == 403
    athlete = await db.get(User, athlete_id)
    athlete.status = UserStatus.blocked
    profile.birthdate = today.replace(year=2000)
    await db.commit()
    result = await dashboard_service.squad_status(db, team_id, today)
    assert not any(p.is_birthday for p in result.players)


async def test_empty_squad_preserves_local_date_context(db, birthday_team):
    _, _, team, _, _ = birthday_team
    await db.execute(delete(TeamMembership).where(TeamMembership.team_role == TeamRole.athlete))
    await db.commit()
    today = await dashboard_service.local_today(db, team.id)
    current = await dashboard_service.squad_status(db, team.id, today)
    historical = await dashboard_service.squad_status(db, team.id, today - timedelta(days=1))
    assert current.players == [] and current.is_today is True
    assert historical.players == [] and historical.is_today is False


async def test_current_recipient_can_mark_read_but_cannot_read_another_staff_record(db, birthday_team):
    _, _, _, users, _ = birthday_team
    await _send(db)
    coach, medic = users["coach"].id, users["medic"].id
    coach_row = next(row for row in await _birthday_rows(db) if row.user_id == coach)
    with pytest.raises(HTTPException) as exc:
        await service.mark_read(db, medic, coach_row.id)
    assert exc.value.status_code == 404
    await service.mark_read(db, coach, coach_row.id)
    assert await service.unread_count(db, coach) == 0
    assert len((await service.list_page(db, coach, None, 50)).items) == 1
    assert await service.unread_count(db, medic) == 1
    await service.mark_all_read(db, medic)
    assert await service.unread_count(db, medic) == 0


async def test_lost_chosen_team_hides_old_notification_even_with_another_shared_team(db, birthday_team):
    org, _, _, users, _ = birthday_team
    second = Team(org_id=org.id, name="Another Shared Team")
    db.add(second)
    await db.flush()
    db.add_all(
        [
            TeamMembership(user_id=users[key].id, team_id=second.id, team_role=role)
            for key, role in [("athlete", TeamRole.athlete), ("coach", TeamRole.coach)]
        ]
    )
    await db.commit()
    await _send(db)
    coach = users["coach"].id
    row = next(row for row in await _birthday_rows(db) if row.user_id == coach)
    await db.execute(
        delete(TeamMembership).where(TeamMembership.user_id == coach, TeamMembership.team_id == row.team_id)
    )
    await db.commit()
    assert (await service.list_page(db, coach, None, 50)).items == []
    await _send(db)
    assert len([row for row in await _birthday_rows(db) if row.user_id == coach]) == 1


async def test_celery_task_wired_and_rollout_gate_honored(db, birthday_team, monkeypatch):
    from app.celery_app import celery_app
    from app.tasks.notification_tasks import birthdays

    monkeypatch.setattr(settings, "birthday_notifications_enabled", False)
    schedule = celery_app.conf.beat_schedule["notifications-birthdays"]
    assert schedule["task"] == birthdays.name
    assert schedule["schedule"].minute == {0, 15, 30, 45}
    result = birthdays.delay()
    assert result.successful() and result.result == {"candidates": 0}
    assert await _birthday_rows(db) == []
