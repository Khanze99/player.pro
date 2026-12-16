"""Root schema round trip and actor integrity on real PostgreSQL."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models.audit import AuditLog
from app.models.invitation import Invitation
from app.models.system_admin import SystemAdmin
from app.models.user import User
from app.schemas.ops_admin import SystemPasswordIn
from app.services import ops_admin_service
from tests.test_authz import build_org
from tests.test_invitation_migrations import _run

MIGRATION = "20261214_0932_system_root_admin.py"


async def test_root_migration_preserves_existing_invites_and_audit(client, db):
    org = await build_org(client)
    response = await client.post(
        "/api/v1/organizations/invites",
        headers=org["admin"]["headers"],
        json={
            "identifier": "outsider@other.com",
            "global_role": "player",
            "team_role": "athlete",
            "team_ids": [org["team_id"]],
        },
    )
    assert response.status_code == 201
    old_audit = (
        await db.execute(text("SELECT id, actor_id, action, detail, created_at FROM audit_logs ORDER BY id"))
    ).all()
    old_invites = (
        await db.execute(
            text("SELECT id, invited_by, org_id, identifier, status, expires_at FROM invitations ORDER BY id")
        )
    ).all()
    await _run(db, MIGRATION, "downgrade")
    assert (
        await db.execute(text("SELECT id, actor_id, action, detail, created_at FROM audit_logs ORDER BY id"))
    ).all() == old_audit
    await _run(db, MIGRATION, "upgrade")
    await db.commit()
    assert (
        await db.execute(
            text("SELECT id, invited_by, org_id, identifier, status, expires_at FROM invitations ORDER BY id")
        )
    ).all() == old_invites
    assert await db.scalar(text("SELECT count(*) FROM system_admins")) == 0
    response = await client.get("/api/v1/organizations/invites/me", headers=org["outsider"]["headers"])
    assert response.status_code == 200 and response.json()["total"] == 1
    assert response.json()["items"][0]["invited_by"]["id"] == org["admin"]["user_id"]


async def test_downgrade_refuses_to_drop_root_credentials_or_history(db):
    root = await ops_admin_service.set_root_password(
        db, SystemPasswordIn(password=SecretStr("Synthetic-migration-password!"))
    )
    with pytest.raises(RuntimeError, match="system root data exists"):
        await _run(db, MIGRATION, "downgrade")
    assert await db.scalar(select(SystemAdmin.id)) == root.id
    assert (
        await db.scalar(select(AuditLog.system_admin_id).where(AuditLog.action == "ops.password_set"))
        == root.id
    )


@pytest.mark.parametrize("actors", ["both", "neither"])
async def test_database_enforces_one_real_actor_for_audit_and_invitation(client, db, actors):
    org = await build_org(client)
    user = await db.get(User, uuid.UUID(org["admin"]["user_id"]))
    root = await ops_admin_service.set_root_password(
        db, SystemPasswordIn(password=SecretStr("Synthetic-migration-password!"))
    )
    normal_id = user.id if actors == "both" else None
    root_id = root.id if actors == "both" else None
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(
                AuditLog(
                    actor_id=normal_id,
                    system_admin_id=root_id,
                    action="test.actor",
                    resource_type="test",
                    resource_id="synthetic",
                )
            )
            await db.flush()
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(
                Invitation(
                    identifier="synthetic@example.test",
                    org_id=user.org_id,
                    invited_by=normal_id,
                    invited_by_system_admin_id=root_id,
                    global_role="player",
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
            )
            await db.flush()
