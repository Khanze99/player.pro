"""Одно приглашение штаба: весь набор команд применяется на OTP verify."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from app.database import AsyncSessionLocal
from app.models.availability import AvailabilityBaseline
from app.models.enums import InvitationStatus
from app.models.invitation import Invitation, InvitationTeam
from app.models.team import Team, TeamMembership
from app.models.user import User
from app.schemas.organization import InvitationCreateIn
from app.services import invitations_service
from tests.conftest import register_user
from tests.test_invites import _make_admin_with_team


async def _setup(client):
    admin, org, first = await _make_admin_with_team(client)
    second = await client.post("/api/v1/teams", json={"name": "Team B"}, headers=admin["headers"])
    assert second.status_code == 201
    return admin, org, [first["id"], second.json()["id"]]


def _payload(target_ids, **overrides):
    return {
        "identifier": "staff@example.com",
        "global_role": "staff",
        "team_role": "medic",
        "team_ids": target_ids,
        **overrides,
    }


async def _memberships(db, user_id):
    rows = await db.execute(select(TeamMembership).where(TeamMembership.user_id == user_id))
    return {str(row.team_id): row.team_role for row in rows.scalars()}


@pytest.mark.parametrize("role", ["head_coach", "coach", "medic"])
async def test_staff_gets_all_teams_at_otp_login(client, db, caplog, role):
    admin, org, team_ids = await _setup(client)
    with caplog.at_level(logging.INFO, logger="app.services.notify_service"):
        response = await client.post(
            "/api/v1/organizations/invites",
            json=_payload(team_ids, team_role=role),
            headers=admin["headers"],
        )
    assert response.status_code == 201, response.text
    assert set(response.json()["team_ids"]) == set(team_ids)
    assert "team_id" not in response.json()
    notifications = [r for r in caplog.records if "Приглашение" in r.message]
    assert len(notifications) == 1
    assert "Team A" in notifications[0].message and "Team B" in notifications[0].message
    staff = await register_user(client, "staff@example.com")
    me = (await client.get("/api/v1/auth/me", headers=staff["headers"])).json()
    assert me["org_id"] == org["id"] and me["global_role"] == "staff"
    assert await _memberships(db, staff["user_id"]) == dict.fromkeys(team_ids, role)
    assert (await db.execute(select(AvailabilityBaseline))).scalars().all() == []
    invitation = (await db.execute(select(Invitation))).scalar_one()
    assert invitation.status == InvitationStatus.accepted
    # Повторный OTP не дублирует членства и не меняет принятую дату.
    accepted_at = invitation.accepted_at
    await register_user(client, "staff@example.com", device_id="another-device")
    await db.refresh(invitation)
    assert invitation.accepted_at == accepted_at
    assert await _memberships(db, staff["user_id"]) == dict.fromkeys(team_ids, role)


@pytest.mark.parametrize(
    "overrides",
    [
        {"team_ids": []},
        {"team_ids": None},
        {"team_ids": ["not-a-uuid"]},
        {"global_role": "player", "team_role": "athlete"},
        {"global_role": "admin"},
        {"team_role": "athlete"},
        {"team_role": None},
    ],
)
async def test_invalid_multi_team_payload_rejected(client, overrides):
    admin, _org, team_ids = await _setup(client)
    response = await client.post(
        "/api/v1/organizations/invites",
        json=_payload(team_ids, **overrides),
        headers=admin["headers"],
    )
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("case", ["duplicate", "both_fields", "old_field_only", "old_field_null", "too_many"])
async def test_ambiguous_or_oversized_targets_rejected(client, case):
    admin, _org, team_ids = await _setup(client)
    payload = _payload(team_ids)
    if case == "duplicate":
        payload["team_ids"] = [team_ids[0], team_ids[0]]
    elif case == "both_fields":
        payload["team_id"] = team_ids[0]
    elif case in ("old_field_only", "old_field_null"):
        del payload["team_ids"]
        payload["team_id"] = team_ids[0] if case == "old_field_only" else None
    else:
        payload["team_ids"] = [str(uuid.uuid4()) for _ in range(101)]
    response = await client.post("/api/v1/organizations/invites", json=payload, headers=admin["headers"])
    assert response.status_code == 422


@pytest.mark.parametrize("case", ["foreign", "missing"])
async def test_invalid_target_does_not_revoke_previous_invitation(client, db, case):
    admin, _org, team_ids = await _setup(client)
    previous = await client.post(
        "/api/v1/organizations/invites", json=_payload(team_ids), headers=admin["headers"]
    )
    assert previous.status_code == 201
    if case == "foreign":
        outsider = await register_user(client, "outsider@example.com")
        await client.post("/api/v1/organizations", json={"name": "Other"}, headers=outsider["headers"])
        team = await client.post("/api/v1/teams", json={"name": "Other"}, headers=outsider["headers"])
        invalid_id = team.json()["id"]
    else:
        invalid_id = str(uuid.uuid4())
    response = await client.post(
        "/api/v1/organizations/invites",
        json=_payload([team_ids[0], invalid_id]),
        headers=admin["headers"],
    )
    assert response.status_code == 404
    invitation = (await db.execute(select(Invitation))).scalar_one()
    assert invitation.status == InvitationStatus.pending


async def test_staff_invite_preserves_other_memberships(client, db):
    admin, _org, team_ids = await _setup(client)
    third = await client.post("/api/v1/teams", json={"name": "Team C"}, headers=admin["headers"])
    await client.post(
        "/api/v1/organizations/invites",
        json={**_payload(team_ids), "team_ids": [third.json()["id"]], "team_role": "coach"},
        headers=admin["headers"],
    )
    staff = await register_user(client, "staff@example.com")
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(team_ids), headers=admin["headers"]
    )
    assert response.status_code == 201
    accepted = await client.post(
        f"/api/v1/organizations/invites/{response.json()['id']}/accept", headers=staff["headers"]
    )
    assert accepted.status_code == 200, accepted.text
    assert await _memberships(db, staff["user_id"]) == {
        **dict.fromkeys(team_ids, "medic"),
        third.json()["id"]: "coach",
    }


@pytest.mark.parametrize("case", ["moved_team", "category", "other_org", "expired", "revoked"])
async def test_conflict_at_accept_applies_no_part_of_invitation(client, db, case):
    admin, org, team_ids = await _setup(client)
    staff = await register_user(client, "staff@example.com")
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(team_ids), headers=admin["headers"]
    )
    assert response.status_code == 201
    invitation = (await db.execute(select(Invitation))).scalar_one()
    if case in ("moved_team", "other_org"):
        outsider = await register_user(client, "outside@example.com")
        other = await client.post(
            "/api/v1/organizations", json={"name": "Other"}, headers=outsider["headers"]
        )
        if case == "moved_team":
            team = await db.get(Team, uuid.UUID(team_ids[1]))
            team.org_id = uuid.UUID(other.json()["id"])
        else:
            user = await db.get(User, uuid.UUID(staff["user_id"]))
            user.org_id = uuid.UUID(other.json()["id"])
    elif case == "category":
        third = Team(org_id=uuid.UUID(org["id"]), name="Team C")
        db.add(third)
        await db.flush()
        db.add(TeamMembership(user_id=uuid.UUID(staff["user_id"]), team_id=third.id, team_role="athlete"))
    elif case == "expired":
        invitation.expires_at = datetime.now(UTC) - timedelta(days=1)
    else:
        invitation.status = InvitationStatus.revoked
    await db.commit()
    accepted = await client.post(
        f"/api/v1/organizations/invites/{response.json()['id']}/accept", headers=staff["headers"]
    )
    assert accepted.status_code == (410 if case == "expired" else 409)
    await db.refresh(invitation)
    memberships = await _memberships(db, staff["user_id"])
    assert not set(team_ids) & memberships.keys()
    me = (await client.get("/api/v1/auth/me", headers=staff["headers"])).json()
    assert me["global_role"] == "player"
    if case != "other_org":
        assert me["org_id"] is None
    expected = {"expired": "expired", "revoked": "revoked"}.get(case, "pending")
    assert invitation.status == expected


async def test_replacement_applies_only_latest_set(client, db):
    admin, _org, team_ids = await _setup(client)
    first = await client.post(
        "/api/v1/organizations/invites", json=_payload(team_ids), headers=admin["headers"]
    )
    second = await client.post(
        "/api/v1/organizations/invites", json=_payload([team_ids[1]]), headers=admin["headers"]
    )
    assert first.status_code == second.status_code == 201
    staff = await register_user(client, "staff@example.com")
    assert await _memberships(db, staff["user_id"]) == {team_ids[1]: "medic"}
    statuses = list((await db.execute(select(Invitation.status).order_by(Invitation.created_at))).scalars())
    assert statuses == [InvitationStatus.revoked, InvitationStatus.accepted]


async def test_non_admin_cannot_create_multi_team_invite(client):
    _admin, _org, team_ids = await _setup(client)
    user = await register_user(client, "plain@example.com")
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(team_ids), headers=user["headers"]
    )
    assert response.status_code == 403


async def test_parallel_consumption_does_not_duplicate_memberships(client, db):
    admin, _org, team_ids = await _setup(client)
    staff = await register_user(client, "staff@example.com")
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(team_ids), headers=admin["headers"]
    )

    async def consume():
        async with AsyncSessionLocal() as session:
            user = await session.get(User, uuid.UUID(staff["user_id"]))
            await invitations_service.accept_invitation(session, user, uuid.UUID(response.json()["id"]))

    await asyncio.wait_for(asyncio.gather(consume(), consume()), timeout=10)
    assert await _memberships(db, staff["user_id"]) == dict.fromkeys(team_ids, "medic")


async def test_parallel_creation_leaves_one_pending_invitation(client, db):
    admin, _org, team_ids = await _setup(client)

    async def create(targets):
        async with AsyncSessionLocal() as session:
            sender = await session.get(User, uuid.UUID(admin["user_id"]))
            await invitations_service.create_invitation(
                session, sender, InvitationCreateIn(**_payload(targets))
            )

    await asyncio.wait_for(asyncio.gather(create(team_ids), create([team_ids[1]])), timeout=10)
    statuses = list((await db.scalars(select(Invitation.status))).all())
    assert sorted(statuses) == ["pending", "revoked"]


async def test_existing_category_conflict_rejected_before_creation(client, db):
    admin, org, team_ids = await _setup(client)
    athlete = await register_user(client, "staff@example.com")
    third = Team(org_id=uuid.UUID(org["id"]), name="Athletes")
    db.add(third)
    await db.flush()
    user = await db.get(User, uuid.UUID(athlete["user_id"]))
    user.org_id = uuid.UUID(org["id"])
    db.add(TeamMembership(user_id=user.id, team_id=third.id, team_role="athlete"))
    await db.commit()
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(team_ids), headers=admin["headers"]
    )
    assert response.status_code == 409
    assert list(await db.scalars(select(Invitation))) == []


async def test_deleting_invitation_cascades_all_team_targets(client, db):
    admin, _org, team_ids = await _setup(client)
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(team_ids), headers=admin["headers"]
    )
    assert response.status_code == 201
    invitation_id = uuid.UUID(response.json()["id"])
    await db.execute(delete(Invitation).where(Invitation.id == invitation_id))
    await db.commit()
    assert list(await db.scalars(select(InvitationTeam))) == []
