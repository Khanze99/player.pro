"""Приглашение существующему аккаунту появляется в обычной ленте до вступления."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Invitation, Notification
from app.services import notifications_service
from tests.conftest import register_user
from tests.test_incoming_invites import _action, _setup
from tests.test_invites import _make_admin_with_team
from tests.test_notifications import _feed, _unread


async def test_existing_account_gets_invitation_in_feed_before_joining(client):
    _admin, recipient, org, team, invitation_id = await _setup(client)
    items = await _feed(client, recipient)
    assert len(items) == 1
    notification = items[0]
    assert notification["type"] == "team_invitation"
    assert notification["team_id"] is None
    assert notification["invitation"] == {
        "id": invitation_id,
        "organization_name": org["name"],
        "team_names": [team["name"]],
        "status": "pending",
    }
    assert await _unread(client, recipient) == 1
    me = (await client.get("/api/v1/auth/me", headers=recipient["headers"])).json()
    assert me["org_id"] is None and me["teams"] == []
    assert "existing@example.com" not in str(items)


async def test_invitation_notification_is_idempotent_and_private(client, db):
    _admin, recipient, org, team, invitation_id = await _setup(client)
    invitation = await db.get(Invitation, uuid.UUID(invitation_id))
    await notifications_service.notify_invitation(db, invitation, org["name"], [team["name"]])
    await notifications_service.notify_invitation(db, invitation, org["name"], [team["name"]])
    await db.commit()
    assert len(await _feed(client, recipient)) == 1
    outsider = await register_user(client, "outsider@example.com")
    assert await _feed(client, outsider) == []


async def test_reading_invitation_notification_does_not_accept_or_decline(client, db):
    _admin, recipient, _org, _team, invitation_id = await _setup(client)
    item = (await _feed(client, recipient))[0]
    response = await client.post(f"/api/v1/notifications/{item['id']}/read", headers=recipient["headers"])
    assert response.status_code == 204
    assert await _unread(client, recipient) == 0
    invitation = await db.get(Invitation, uuid.UUID(invitation_id))
    assert invitation.status == "pending"
    inbox = await client.get("/api/v1/organizations/invites/me", headers=recipient["headers"])
    assert inbox.json()["total"] == 1


@pytest.mark.parametrize("action,status", [("accept", "accepted"), ("decline", "declined")])
async def test_decision_updates_notification_and_clears_unread(client, action, status):
    _admin, recipient, _org, _team, invitation_id = await _setup(client)
    response = await client.post(_action(invitation_id, action), headers=recipient["headers"])
    assert response.status_code == 200
    items = await _feed(client, recipient)
    assert items[0]["invitation"]["status"] == status
    assert items[0]["read_at"] is not None
    assert await _unread(client, recipient) == 0


async def test_replacement_marks_previous_notification_revoked(client):
    admin, recipient, _org, team, _invitation_id = await _setup(client)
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
    assert response.status_code == 201
    items = await _feed(client, recipient)
    assert [item["invitation"]["status"] for item in items] == ["pending", "revoked"]
    assert await _unread(client, recipient) == 1


async def test_expired_invitation_is_labelled_as_expired_in_history(client, db):
    _admin, recipient, _org, _team, _invitation_id = await _setup(client)
    notification = (await db.scalars(select(Notification))).one()
    notification.payload = {
        **notification.payload,
        "expires_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
    }
    await db.commit()
    assert (await _feed(client, recipient))[0]["invitation"]["status"] == "expired"


async def test_new_account_keeps_first_otp_flow_without_unnecessary_invite_notification(client):
    admin, _org, team = await _make_admin_with_team(client)
    response = await client.post(
        "/api/v1/organizations/invites",
        json={
            "identifier": "new@example.com",
            "global_role": "player",
            "team_role": "athlete",
            "team_ids": [team["id"]],
        },
        headers=admin["headers"],
    )
    assert response.status_code == 201
    recipient = await register_user(client, "new@example.com")
    assert await _feed(client, recipient) == []
