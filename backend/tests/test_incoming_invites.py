"""Существующий аккаунт принимает приглашение в текущей сессии, не на OTP."""

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select, text

from app.database import AsyncSessionLocal
from app.models import (
    AvailabilityBaseline,
    Invitation,
    RpeEntry,
    TeamMembership,
    User,
    WellnessEntry,
)
from app.services import invitations_service
from tests.conftest import register_user
from tests.test_invitation_migrations import _run
from tests.test_invites import _make_admin_with_team


async def _setup(client):
    admin, org, team = await _make_admin_with_team(client)
    recipient = await register_user(client, "existing@example.com")
    response = await client.post(
        "/api/v1/organizations/invites",
        json={
            "identifier": "existing@example.com",
            "global_role": "player",
            "team_role": "athlete",
            "team_ids": [team["id"]],
        },
        headers=admin["headers"],
    )
    assert response.status_code == 201, response.text
    return admin, recipient, org, team, response.json()["id"]


def _action(invitation_id, action):
    return f"/api/v1/organizations/invites/{invitation_id}/{action}"


async def test_existing_account_sees_invite_without_membership_or_relogin(client):
    _admin, recipient, org, team, invitation_id = await _setup(client)
    response = await client.get("/api/v1/organizations/invites/me", headers=recipient["headers"])
    assert response.status_code == 200, response.text
    page = response.json()
    assert page["total"] == 1 and page["page"] == 1 and page["size"] == 20
    item = page["items"][0]
    assert item["id"] == invitation_id and item["organization"]["id"] == org["id"]
    assert item["teams"] == [{"id": team["id"], "name": team["name"]}]
    assert item["can_accept"] is True
    assert "identifier" not in item and "email" not in item["invited_by"]
    me = (await client.get("/api/v1/auth/me", headers=recipient["headers"])).json()
    assert me["org_id"] is None and me["teams"] == []


async def test_repeated_otp_does_not_accept_existing_account_invitation(client, db):
    _admin, _recipient, _org, _team, invitation_id = await _setup(client)
    recipient = await register_user(client, "existing@example.com", device_id="another-device")
    me = (await client.get("/api/v1/auth/me", headers=recipient["headers"])).json()
    assert me["org_id"] is None and me["teams"] == []
    invitation = await db.get(Invitation, uuid.UUID(invitation_id))
    assert invitation.status == "pending"


async def test_accept_in_current_session_keeps_history_and_initializes_availability(client, db):
    _admin, recipient, org, team, invitation_id = await _setup(client)
    user_id = uuid.UUID(recipient["user_id"])
    db.add(
        WellnessEntry(
            athlete_id=user_id, date=date.today(), mood=7, energy=7, sleep_quality=8, stress=3, soreness=2
        )
    )
    db.add(
        RpeEntry(
            athlete_id=user_id,
            date=date.today(),
            exertion=5,
            performance=7,
            duration_min=60,
            session_load=300,
        )
    )
    await db.commit()
    response = await client.post(_action(invitation_id, "accept"), headers=recipient["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "accepted"
    me = (await client.get("/api/v1/auth/me", headers=recipient["headers"])).json()
    assert me["org_id"] == org["id"] and me["teams"][0]["team_id"] == team["id"]
    for model in (WellnessEntry, RpeEntry, AvailabilityBaseline):
        assert (
            await db.scalar(select(func.count()).select_from(model).where(model.athlete_id == user_id)) == 1
        )
    repeat = await client.post(_action(invitation_id, "accept"), headers=recipient["headers"])
    assert repeat.status_code == 200
    assert repeat.json() == response.json()
    assert (await client.get("/api/v1/organizations/invites/me", headers=recipient["headers"])).json()[
        "total"
    ] == 0


async def test_decline_is_idempotent_and_does_not_join_even_after_otp(client, db):
    _admin, recipient, _org, _team, invitation_id = await _setup(client)
    for _ in range(2):
        response = await client.post(_action(invitation_id, "decline"), headers=recipient["headers"])
        assert response.status_code == 200 and response.json()["status"] == "declined"
    assert (
        await client.post(_action(invitation_id, "accept"), headers=recipient["headers"])
    ).status_code == 409
    recipient = await register_user(client, "existing@example.com", device_id="another-device")
    me = (await client.get("/api/v1/auth/me", headers=recipient["headers"])).json()
    assert me["org_id"] is None and me["teams"] == []
    assert await db.scalar(select(func.count()).select_from(AvailabilityBaseline)) == 0


@pytest.mark.parametrize("action", ["accept", "decline"])
async def test_other_user_cannot_decide_or_list_invitation(client, action):
    _admin, recipient, _org, _team, invitation_id = await _setup(client)
    outsider = await register_user(client, "outsider@example.com")
    page = (await client.get("/api/v1/organizations/invites/me", headers=outsider["headers"])).json()
    assert page["total"] == 0
    assert (await client.post(_action(invitation_id, action), headers=outsider["headers"])).status_code == 404
    assert (
        await client.post(_action(str(uuid.uuid4()), action), headers=recipient["headers"])
    ).status_code == 404
    assert (await client.post(_action(invitation_id, action))).status_code == 401


@pytest.mark.parametrize("case", ["expired", "revoked", "other_org", "role_conflict", "sender_left"])
async def test_accept_rechecks_state_and_applies_nothing_on_conflict(client, db, case):
    admin, recipient, _org, _team, invitation_id = await _setup(client)
    invitation = await db.get(Invitation, uuid.UUID(invitation_id))
    if case == "expired":
        invitation.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    elif case == "revoked":
        invitation.status = "revoked"
    elif case == "sender_left":
        sender = await db.get(User, uuid.UUID(admin["user_id"]))
        sender.org_id = None
    elif case == "other_org":
        await client.post("/api/v1/organizations", json={"name": "Other"}, headers=recipient["headers"])
    else:
        sender_membership = (
            await db.scalars(
                select(TeamMembership).where(TeamMembership.user_id == uuid.UUID(admin["user_id"]))
            )
        ).one()
        user = await db.get(User, uuid.UUID(recipient["user_id"]))
        user.org_id = invitation.org_id
        db.add(TeamMembership(user_id=user.id, team_id=sender_membership.team_id, team_role="coach"))
        # Конфликт категории в другой команде не должен превратиться в понижение роли.
        from app.models import Team

        other_team = Team(org_id=invitation.org_id, name="Staff only")
        db.add(other_team)
        await db.flush()
        db.add(TeamMembership(user_id=user.id, team_id=other_team.id, team_role="coach"))
    await db.commit()
    response = await client.post(_action(invitation_id, "accept"), headers=recipient["headers"])
    assert response.status_code == (410 if case == "expired" else 409), response.text
    assert await db.scalar(select(func.count()).select_from(AvailabilityBaseline)) == 0


async def test_recipient_binding_survives_contact_change_and_cannot_be_taken_over(client, db):
    _admin, recipient, _org, _team, invitation_id = await _setup(client)
    user = await db.get(User, uuid.UUID(recipient["user_id"]))
    user.email = "changed@example.com"
    await db.commit()
    other = await register_user(client, "existing@example.com")
    assert (await client.get("/api/v1/organizations/invites/me", headers=other["headers"])).json()[
        "total"
    ] == 0
    response = await client.post(_action(invitation_id, "accept"), headers=recipient["headers"])
    assert response.status_code == 200, response.text


async def test_old_unbound_invitation_requires_verified_contact(client, db):
    _admin, recipient, _org, _team, invitation_id = await _setup(client)
    invitation = await db.get(Invitation, uuid.UUID(invitation_id))
    invitation.recipient_user_id = None
    user = await db.get(User, uuid.UUID(recipient["user_id"]))
    user.email_verified = False
    await db.commit()
    response = await client.get("/api/v1/organizations/invites/me", headers=recipient["headers"])
    assert response.json()["total"] == 0
    assert (
        await client.post(_action(invitation_id, "accept"), headers=recipient["headers"])
    ).status_code == 404
    user.email_verified = True
    await db.commit()
    assert (
        await client.post(_action(invitation_id, "accept"), headers=recipient["headers"])
    ).status_code == 200


async def test_recipient_migration_round_trip_preserves_old_pending_invitation(client, db):
    admin, _org, _team = await _make_admin_with_team(client)
    recipient = await register_user(client, "old@example.com")
    filename = "20261207_1750_invitation_recipients.py"
    await _run(db, filename, "downgrade")
    invitation_id = uuid.uuid4()
    await db.execute(
        text(
            "INSERT INTO invitations (id, identifier, org_id, global_role, status, invited_by, expires_at) "
            "SELECT :id, 'old@example.com', org_id, 'player', 'pending', id, :expires "
            "FROM users WHERE id=:sender"
        ),
        {
            "id": invitation_id,
            "sender": uuid.UUID(admin["user_id"]),
            "expires": datetime.now(UTC) + timedelta(days=1),
        },
    )
    await _run(db, filename, "upgrade")
    await db.commit()
    response = await client.get("/api/v1/organizations/invites/me", headers=recipient["headers"])
    assert response.json()["items"][0]["id"] == str(invitation_id)
    response = await client.post(_action(invitation_id, "accept"), headers=recipient["headers"])
    assert response.status_code == 200
    await _run(db, filename, "downgrade")
    await _run(db, filename, "upgrade")
    await db.commit()
    row = await db.execute(text("SELECT status FROM invitations WHERE id=:id"), {"id": invitation_id})
    assert row.scalar_one() == "accepted"


async def test_migration_downgrade_refuses_to_lose_pending_recipient_binding(client, db):
    await _setup(client)
    with pytest.raises(RuntimeError, match="bound pending"):
        await _run(db, "20261207_1750_invitation_recipients.py", "downgrade")


async def test_parallel_accept_is_idempotent(client, db):
    _admin, recipient, _org, _team, invitation_id = await _setup(client)

    async def accept():
        async with AsyncSessionLocal() as session:
            user = await session.get(User, uuid.UUID(recipient["user_id"]))
            return await invitations_service.accept_invitation(session, user, uuid.UUID(invitation_id))

    await asyncio.wait_for(asyncio.gather(accept(), accept()), timeout=10)
    assert (
        await db.scalar(
            select(func.count())
            .select_from(TeamMembership)
            .where(TeamMembership.user_id == uuid.UUID(recipient["user_id"]))
        )
        == 1
    )
