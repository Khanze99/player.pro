"""Перенос всех привязок приглашений и откат на реальной PostgreSQL."""

import importlib.util
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text

from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models.invitation import Invitation
from tests.conftest import register_user
from tests.test_multi_team_invites import _memberships, _payload, _setup

ADD_TEAMS = "20261206_2235_staff_multi_team_invitations.py"
DROP_TEAM_ID = "20261207_0001_move_invitation_teams_drop_team_id.py"


async def _run(db, filename, action):
    path = Path(__file__).parents[1] / "alembic/versions" / filename
    spec = importlib.util.spec_from_file_location("invitation_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    connection = await db.connection()

    def execute(sync_connection):
        with Operations.context(MigrationContext.configure(sync_connection)):
            getattr(module, action)()

    await connection.run_sync(execute)


async def _insert_old_invitation(db, admin, org, *, status, team_id, role="staff"):
    invitation_id = uuid.uuid4()
    now = datetime.now(UTC)
    await db.execute(
        text(
            "INSERT INTO invitations "
            "(id, identifier, org_id, global_role, team_id, team_role, status, invited_by, "
            "created_at, expires_at, accepted_at) "
            "VALUES (:id, :identifier, :org, :role, :team, :team_role, "
            ":status, :admin, :created, :expires, :accepted)"
        ),
        {
            "id": invitation_id,
            "identifier": f"{invitation_id}@example.com",
            "org": uuid.UUID(org["id"]),
            "role": role,
            "team": uuid.UUID(team_id) if team_id else None,
            "team_role": ("medic" if role == "staff" else "athlete") if team_id else None,
            "status": status,
            "admin": uuid.UUID(admin["user_id"]),
            "created": now,
            "expires": now + timedelta(days=7),
            "accepted": now if status == "accepted" else None,
        },
    )
    return invitation_id


@pytest.mark.parametrize("status", ["pending", "accepted", "expired", "revoked"])
async def test_backfill_preserves_old_team_status_and_timestamps(client, db, status):
    admin, org, team_ids = await _setup(client)
    await _run(db, DROP_TEAM_ID, "downgrade")
    invitation_id = await _insert_old_invitation(
        db, admin, org, status=status, team_id=team_ids[0], role="player"
    )
    before = (
        (await db.execute(text("SELECT * FROM invitations WHERE id=:id"), {"id": invitation_id}))
        .mappings()
        .one()
    )
    await _run(db, DROP_TEAM_ID, "upgrade")
    await db.commit()
    invitation = await db.get(Invitation, invitation_id)
    assert invitation.team_ids == [uuid.UUID(team_ids[0])]
    assert invitation.status == status
    assert invitation.team_role == "athlete" and invitation.global_role == "player"
    assert invitation.created_at == before["created_at"]
    assert invitation.expires_at == before["expires_at"]
    assert invitation.accepted_at == before["accepted_at"]
    assert (
        await db.scalar(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name='invitations' AND column_name='team_id'"
            )
        )
        == 0
    )
    if status == "pending":
        athlete = await register_user(client, invitation.identifier)
        assert await _memberships(db, athlete["user_id"]) == {team_ids[0]: "athlete"}
        await db.refresh(invitation)
        assert invitation.status == "accepted"


@pytest.mark.parametrize("overlap", [False, True])
async def test_backfill_merges_primary_and_previously_added_teams_without_duplicates(client, db, overlap):
    admin, org, team_ids = await _setup(client)
    await _run(db, DROP_TEAM_ID, "downgrade")
    invitation_id = await _insert_old_invitation(db, admin, org, status="pending", team_id=team_ids[0])
    targets = team_ids if overlap else team_ids[1:]
    for team_id in targets:
        await db.execute(
            text("INSERT INTO invitation_teams VALUES (:invitation, :team)"),
            {"invitation": invitation_id, "team": uuid.UUID(team_id)},
        )
    await _run(db, DROP_TEAM_ID, "upgrade")
    await db.commit()
    invitation = await db.get(Invitation, invitation_id)
    assert set(invitation.team_ids) == {uuid.UUID(team_id) for team_id in team_ids}
    staff = await register_user(client, invitation.identifier)
    assert await _memberships(db, staff["user_id"]) == dict.fromkeys(team_ids, "medic")


async def test_org_only_invitation_remains_without_teams(client, db):
    admin, org, _team_ids = await _setup(client)
    await _run(db, DROP_TEAM_ID, "downgrade")
    invitation_id = await _insert_old_invitation(db, admin, org, status="pending", team_id=None, role="admin")
    await _run(db, DROP_TEAM_ID, "upgrade")
    await db.commit()
    invitation = await db.get(Invitation, invitation_id)
    assert invitation.team_ids == [] and invitation.team_role is None
    invited = await register_user(client, invitation.identifier)
    me = (await client.get("/api/v1/auth/me", headers=invited["headers"])).json()
    assert me["org_id"] == org["id"] and me["global_role"] == "admin"
    assert await _memberships(db, invited["user_id"]) == {}


async def test_downgrade_and_upgrade_preserve_entire_multi_team_invitation(client, db):
    admin, _org, team_ids = await _setup(client)
    third = (await client.post("/api/v1/teams", json={"name": "Team C"}, headers=admin["headers"])).json()
    team_ids.append(third["id"])
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload(team_ids), headers=admin["headers"]
    )
    assert response.status_code == 201
    await _run(db, DROP_TEAM_ID, "downgrade")
    # Первая миграция не даст потерять дополнительные pending-назначения при полном откате.
    with pytest.raises(RuntimeError, match="Accept or revoke"):
        await _run(db, ADD_TEAMS, "downgrade")
    invitation_id = uuid.UUID(response.json()["id"])
    primary = await db.scalar(text("SELECT team_id FROM invitations WHERE id=:id"), {"id": invitation_id})
    additional = set(
        (
            await db.scalars(
                text("SELECT team_id FROM invitation_teams WHERE invitation_id=:id"), {"id": invitation_id}
            )
        ).all()
    )
    assert {primary} | additional == {uuid.UUID(team_id) for team_id in team_ids}
    assert len(additional) == 2
    await _run(db, DROP_TEAM_ID, "upgrade")
    await db.commit()
    invitation = await db.get(Invitation, invitation_id)
    assert set(invitation.team_ids) == {uuid.UUID(team_id) for team_id in team_ids}
    staff = await register_user(client, "staff@example.com")
    assert await _memberships(db, staff["user_id"]) == dict.fromkeys(team_ids, "medic")


async def test_both_migrations_roundtrip_preserves_single_team_pending_invite(client, db):
    admin, _org, team_ids = await _setup(client)
    response = await client.post(
        "/api/v1/organizations/invites", json=_payload([team_ids[0]]), headers=admin["headers"]
    )
    assert response.status_code == 201
    await _run(db, DROP_TEAM_ID, "downgrade")
    await _run(db, ADD_TEAMS, "downgrade")
    await _run(db, ADD_TEAMS, "upgrade")
    await _run(db, DROP_TEAM_ID, "upgrade")
    await db.commit()
    invitation = await db.get(Invitation, uuid.UUID(response.json()["id"]))
    assert invitation.team_ids == [uuid.UUID(team_ids[0])]
    staff = await register_user(client, "staff@example.com")
    assert await _memberships(db, staff["user_id"]) == {team_ids[0]: "medic"}
