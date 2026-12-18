"""Тренеры приглашают только в свои команды, без назначения привилегий."""

import uuid

import pytest
from sqlalchemy import select

from app.models import Invitation, Organization, Team, TeamMembership, User
from tests.conftest import register_user
from tests.test_invites import _make_admin_with_team


async def _setup(client, db, sender_role="head_coach"):
    admin, org, first = await _make_admin_with_team(client)
    teams = [first["id"]]
    for name in ("Team B", "Team C"):
        response = await client.post("/api/v1/teams", json={"name": name}, headers=admin["headers"])
        assert response.status_code == 201
        teams.append(response.json()["id"])
    head = await register_user(client, "head@example.com")
    user = await db.get(User, uuid.UUID(head["user_id"]))
    user.org_id = uuid.UUID(org["id"])
    user.global_role = "staff"
    for index, team_id in enumerate(teams):
        db.add(
            TeamMembership(
                user_id=user.id, team_id=uuid.UUID(team_id), team_role=sender_role if index < 2 else "medic"
            )
        )
    await db.commit()
    return admin, head, org, teams


def _payload(teams, role="coach", identifier="invitee@example.com"):
    return {
        "identifier": identifier,
        "team_ids": teams,
        "global_role": "player" if role == "athlete" else "staff",
        "team_role": role,
    }


@pytest.mark.parametrize("sender_role", ["coach", "head_coach", "fitness_coach"])
@pytest.mark.parametrize(
    "role", ["athlete", "coach", "fitness_coach", "medic", "rehab_specialist", "masseur"]
)
async def test_coach_invites_and_otp_applies_all_authorized_teams(client, db, role, sender_role):
    _admin, head, org, teams = await _setup(client, db, sender_role)
    targets = teams[:1] if role == "athlete" else teams[:2]
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(targets, role), headers=head["headers"]
    )
    assert response.status_code == 201, response.text
    recipient = await register_user(client, "invitee@example.com")
    me = (await client.get("/api/v1/auth/me", headers=recipient["headers"])).json()
    assert me["org_id"] == org["id"]
    assert {t["team_id"]: t["team_role"] for t in me["teams"]} == dict.fromkeys(targets, role)


@pytest.mark.parametrize(
    "target", ["medic_team", "foreign_org", "missing", "no_membership", "foreign_membership"]
)
async def test_head_coach_cannot_include_unauthorized_team(client, db, target):
    _admin, head, _org, teams = await _setup(client, db)
    invalid_id = teams[2]
    if target == "missing":
        invalid_id = str(uuid.uuid4())
    elif target == "no_membership":
        team = Team(org_id=uuid.UUID(_org["id"]), name="No membership")
        db.add(team)
        await db.commit()
        invalid_id = str(team.id)
    elif target in ("foreign_org", "foreign_membership"):
        org = Organization(name="Other")
        db.add(org)
        await db.flush()
        team = Team(org_id=org.id, name="Foreign")
        db.add(team)
        await db.flush()
        if target == "foreign_membership":
            db.add(TeamMembership(user_id=uuid.UUID(head["user_id"]), team_id=team.id, team_role="coach"))
        await db.commit()
        invalid_id = str(team.id)
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload([teams[0], invalid_id]), headers=head["headers"]
    )
    assert response.status_code == 404
    assert (await db.scalars(select(Invitation))).all() == []


@pytest.mark.parametrize("role", ["admin", "head_coach", "org_player"])
async def test_head_coach_cannot_grant_privileged_or_organization_only_roles(client, db, role):
    _admin, head, _org, teams = await _setup(client, db)
    payload = (
        _payload(teams[:1], "head_coach")
        if role == "head_coach"
        else {"identifier": "invitee@example.com", "global_role": "admin" if role == "admin" else "player"}
    )
    response = await client.post("/api/v1/organizations/invites", json=payload, headers=head["headers"])
    assert response.status_code == 403


@pytest.mark.parametrize("role", ["medic", "rehab_specialist", "masseur", "athlete"])
async def test_other_team_roles_cannot_invite(client, db, role):
    _admin, head, _org, teams = await _setup(client, db)
    for membership in await db.scalars(
        select(TeamMembership).where(TeamMembership.user_id == uuid.UUID(head["user_id"]))
    ):
        membership.team_role = role
    user = await db.get(User, uuid.UUID(head["user_id"]))
    user.global_role = "player" if role == "athlete" else "staff"
    await db.commit()
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(teams[:1]), headers=head["headers"]
    )
    assert response.status_code in (403, 404)


@pytest.mark.parametrize("protected", ["admin", "head_coach", "other_team"])
async def test_head_coach_cannot_replace_invitation_outside_own_authority(client, db, protected):
    admin, head, _org, teams = await _setup(client, db)
    payload = (
        {"identifier": "invitee@example.com", "global_role": "admin"}
        if protected == "admin"
        else _payload(
            teams[:1] if protected == "head_coach" else teams[2:],
            "head_coach" if protected == "head_coach" else "coach",
        )
    )
    previous = await client.post("/api/v1/organizations/invites", json=payload, headers=admin["headers"])
    assert previous.status_code == 201
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(teams[:1]), headers=head["headers"]
    )
    assert response.status_code == 409, response.text
    invitation = (await db.scalars(select(Invitation))).one()
    assert invitation.status == "pending"
    assert str(invitation.id) == previous.json()["id"]


@pytest.mark.parametrize("recipient_role", ["admin", "head_coach", "medic"])
async def test_head_coach_cannot_change_existing_recipient_roles(client, db, recipient_role):
    admin, head, _org, teams = await _setup(client, db)
    identifier = "admin@example.com"
    if recipient_role != "admin":
        identifier = "invitee@example.com"
        response = await client.post(
            "/api/v1/organizations/invites",
            json=_payload(teams[:1], recipient_role),
            headers=admin["headers"],
        )
        assert response.status_code == 201
        await register_user(client, identifier)
    response = await client.post(
        "/api/v1/organizations/invites",
        json=_payload(teams[:1], identifier=identifier),
        headers=head["headers"],
    )
    assert response.status_code == 403


async def test_admin_can_invite_without_any_team_membership(client, db):
    admin, _head, _org, teams = await _setup(client, db)
    memberships = await db.scalars(
        select(TeamMembership).where(TeamMembership.user_id == uuid.UUID(admin["user_id"]))
    )
    for membership in memberships:
        await db.delete(membership)
    await db.commit()
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(teams), headers=admin["headers"]
    )
    assert response.status_code == 201, response.text
    assert set(response.json()["team_ids"]) == set(teams)


async def test_coach_can_replace_invitation_within_own_authority(client, db):
    admin, head, _org, teams = await _setup(client, db, "coach")
    previous = await client.post(
        "/api/v1/organizations/invites", json=_payload(teams[:2]), headers=admin["headers"]
    )
    assert previous.status_code == 201
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(teams[:1]), headers=head["headers"]
    )
    assert response.status_code == 201, response.text
    statuses = list(await db.scalars(select(Invitation.status).order_by(Invitation.created_at)))
    assert statuses == ["revoked", "pending"]


async def test_coach_can_add_existing_staff_without_changing_other_memberships(client, db):
    admin, head, _org, teams = await _setup(client, db, "coach")
    previous = await client.post(
        "/api/v1/organizations/invites", json=_payload(teams[2:]), headers=admin["headers"]
    )
    assert previous.status_code == 201
    await register_user(client, "invitee@example.com")
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(teams[:2]), headers=head["headers"]
    )
    assert response.status_code == 201, response.text
    recipient = await register_user(client, "invitee@example.com", device_id="another-device")
    accepted = await client.post(
        f"/api/v1/organizations/invites/{response.json()['id']}/accept", headers=recipient["headers"]
    )
    assert accepted.status_code == 200, accepted.text
    me = (await client.get("/api/v1/auth/me", headers=recipient["headers"])).json()
    assert {t["team_id"]: t["team_role"] for t in me["teams"]} == dict.fromkeys(teams, "coach")


async def test_head_coach_can_invite_existing_personal_account(client, db):
    _admin, head, org, teams = await _setup(client, db)
    await register_user(client, "invitee@example.com")
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(teams[:2]), headers=head["headers"]
    )
    assert response.status_code == 201
    recipient = await register_user(client, "invitee@example.com", device_id="another-device")
    accepted = await client.post(
        f"/api/v1/organizations/invites/{response.json()['id']}/accept", headers=recipient["headers"]
    )
    assert accepted.status_code == 200, accepted.text
    me = (await client.get("/api/v1/auth/me", headers=recipient["headers"])).json()
    assert me["org_id"] == org["id"] and me["global_role"] == "staff"


@pytest.mark.parametrize("change", ["sender_lost_role", "recipient_promoted"])
async def test_permissions_rechecked_at_accept_without_breaking_login(client, db, change):
    _admin, head, org, teams = await _setup(client, db)
    recipient = await register_user(client, "invitee@example.com")
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(teams[:2]), headers=head["headers"]
    )
    assert response.status_code == 201
    if change == "sender_lost_role":
        membership = await db.get(TeamMembership, (uuid.UUID(head["user_id"]), uuid.UUID(teams[1])))
        membership.team_role = "medic"
    else:
        user = await db.get(User, uuid.UUID(recipient["user_id"]))
        user.org_id = uuid.UUID(org["id"])
        user.global_role = "admin"
    await db.commit()
    recipient = await register_user(client, "invitee@example.com", device_id="retry-device")
    accepted = await client.post(
        f"/api/v1/organizations/invites/{response.json()['id']}/accept", headers=recipient["headers"]
    )
    assert accepted.status_code == 409
    me = (await client.get("/api/v1/auth/me", headers=recipient["headers"])).json()
    assert me["teams"] == []
    assert me["global_role"] == ("admin" if change == "recipient_promoted" else "player")
    invitation = (await db.scalars(select(Invitation))).one()
    assert invitation.status == "pending"
