"""System root use cases, isolated from product users, OTP and refresh tokens."""

import asyncio
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from celery import group
from celery.result import GroupResult
from fastapi import HTTPException
from kombu.exceptions import OperationalError as BrokerError
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.celery_app import celery_app
from app.core import admin_password, authz
from app.core.actors import SystemAdminActor
from app.core.security import hash_token
from app.models.enums import TeamRole, UserStatus
from app.models.organization import Organization
from app.models.system_admin import SystemAdmin, SystemAdminSession
from app.models.team import Team, TeamMembership
from app.models.user import User
from app.schemas.ops_admin import OpsInvitationIn, OpsLoginIn, OpsRecalcIn, SystemPasswordIn
from app.schemas.organization import InvitationCreateIn
from app.services import audit_service, invitations_service
from app.tasks.analytics_tasks import recalc_athlete

SESSION_SECONDS = 15 * 60
MAX_RECALC_ATHLETES = 100


async def set_root_password(db: AsyncSession, data: SystemPasswordIn) -> SystemAdmin:
    encoded = await admin_password.hash_password(data.password)
    root = await db.scalar(select(SystemAdmin).where(SystemAdmin.username == "root").with_for_update())
    if root is None:
        root = SystemAdmin(username="root", password_hash=encoded, is_active=True)
        db.add(root)
        await db.flush()
    else:
        root.password_hash = encoded
        root.is_active = True
    await _revoke_sessions(db, root.id)
    audit_service.log_system(db, root.id, "ops.password_set", "system_admin", root.id)
    await db.commit()
    return root


async def _revoke_sessions(db: AsyncSession, admin_id: uuid.UUID) -> None:
    await db.execute(
        update(SystemAdminSession).where(SystemAdminSession.system_admin_id == admin_id).values(revoked=True)
    )


async def disable_root(db: AsyncSession) -> None:
    root = await db.scalar(select(SystemAdmin).where(SystemAdmin.username == "root").with_for_update())
    if root is None:
        raise HTTPException(status_code=404, detail="Сначала создайте системного root")
    root.is_active = False
    await _revoke_sessions(db, root.id)
    audit_service.log_system(db, root.id, "ops.disabled", "system_admin", root.id)
    await db.commit()


async def login(db: AsyncSession, data: OpsLoginIn) -> dict:
    root = await db.scalar(select(SystemAdmin).where(SystemAdmin.username == "root"))
    encoded = root.password_hash if root is not None else None
    await db.commit()
    valid = encoded is not None and await admin_password.verify_password(encoded, data.password)
    root = await db.scalar(
        select(SystemAdmin)
        .where(SystemAdmin.username == "root")
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        not valid
        or root is None
        or not root.is_active
        or data.username != "root"
        or root.password_hash != encoded
    ):
        raise HTTPException(status_code=400, detail="Неверный логин или пароль")
    authz.require_system_admin(root)
    await _revoke_sessions(db, root.id)
    raw_token = secrets.token_urlsafe(48)
    expires = datetime.now(UTC) + timedelta(seconds=SESSION_SECONDS)
    db.add(SystemAdminSession(system_admin_id=root.id, token_hash=hash_token(raw_token), expires_at=expires))
    audit_service.log_system(db, root.id, "ops.login", "system_admin", root.id)
    await db.commit()
    return {"token": raw_token, "expires_at": int(expires.timestamp())}


async def current_operator(db: AsyncSession, session: dict) -> SystemAdmin | None:
    expires, token = session.get("expires_at"), session.get("token")
    if not isinstance(expires, int) or expires <= datetime.now(UTC).timestamp():
        return None
    if not isinstance(token, str) or len(token) != 64:
        return None
    root = await db.scalar(
        select(SystemAdmin)
        .join(SystemAdminSession, SystemAdminSession.system_admin_id == SystemAdmin.id)
        .where(
            SystemAdminSession.token_hash == hash_token(token),
            SystemAdminSession.revoked.is_(False),
            SystemAdminSession.expires_at > datetime.now(UTC),
            SystemAdmin.is_active.is_(True),
        )
    )
    return root


async def logout(db: AsyncSession, session: dict) -> None:
    token = session.get("token")
    if not isinstance(token, str):
        return
    row = await db.scalar(
        select(SystemAdminSession).where(SystemAdminSession.token_hash == hash_token(token))
    )
    if row is not None:
        row.revoked = True
        audit_service.log_system(db, row.system_admin_id, "ops.logout", "system_admin", row.system_admin_id)
        await db.commit()


async def invite(db: AsyncSession, root: SystemAdmin, data: OpsInvitationIn) -> uuid.UUID:
    authz.require_system_admin(root)
    if await db.get(Organization, data.org_id) is None:
        raise HTTPException(status_code=404, detail="Организация не найдена")
    audit_service.log_system(
        db,
        root.id,
        "ops.invite",
        "organization",
        data.org_id,
        {
            "team_ids": [str(team_id) for team_id in data.team_ids],
            "global_role": data.global_role.value,
            "team_role": data.team_role.value if data.team_role else None,
        },
    )
    invitation = await invitations_service.create_invitation(
        db,
        SystemAdminActor(root.id, data.org_id),
        InvitationCreateIn.model_validate(data.model_dump(exclude={"confirm", "org_id"})),
    )
    return invitation.id


async def operation_choices(db: AsyncSession, root: SystemAdmin) -> dict:
    authz.require_system_admin(root)
    return {
        "organizations": list(await db.scalars(select(Organization).order_by(Organization.name))),
        "teams": list(await db.scalars(select(Team).order_by(Team.name))),
    }


async def _recalc_targets(db: AsyncSession, root: SystemAdmin, data: OpsRecalcIn) -> list[uuid.UUID]:
    authz.require_system_admin(root)
    statement = (
        select(User.id)
        .join(TeamMembership, TeamMembership.user_id == User.id)
        .join(Team, Team.id == TeamMembership.team_id)
        .where(
            User.org_id == data.org_id,
            Team.org_id == data.org_id,
            User.status == UserStatus.active,
            TeamMembership.team_role == TeamRole.athlete,
        )
        .distinct()
        .limit(MAX_RECALC_ATHLETES + 1)
    )
    statement = (
        statement.where(Team.id == data.resource_id)
        if data.scope == "team"
        else statement.where(User.id == data.resource_id)
    )
    targets = list(await db.scalars(statement))
    if not targets:
        raise HTTPException(status_code=404, detail="Нет активных спортсменов в выбранной организации")
    if len(targets) > MAX_RECALC_ATHLETES:
        raise HTTPException(status_code=422, detail="За один запуск допустимо не более 100 спортсменов")
    return targets


def _dispatch(targets: list[uuid.UUID], end_date: str) -> str:
    result = group(recalc_athlete.s(str(target), end_date, notify=False) for target in targets).apply_async()
    result.save()
    return result.id


async def enqueue_recalc(db: AsyncSession, root: SystemAdmin, data: OpsRecalcIn) -> str:
    if data.end_date > datetime.now(UTC).date():
        raise HTTPException(status_code=422, detail="Дата пересчёта не может быть в будущем")
    targets = await _recalc_targets(db, root, data)
    await db.commit()
    try:
        task_id = await asyncio.to_thread(_dispatch, targets, data.end_date.isoformat())
    except (BrokerError, RedisError, OSError):
        raise HTTPException(status_code=503, detail="Очередь недоступна, проверьте состояние задач") from None
    audit_service.log_system(
        db,
        root.id,
        "ops.recalc",
        data.scope,
        data.resource_id,
        {
            "org_id": str(data.org_id),
            "task_id": task_id,
            "athletes": len(targets),
            "end_date": data.end_date.isoformat(),
        },
    )
    await db.commit()
    return task_id


def job_status(task_id: str) -> dict:
    result = GroupResult.restore(task_id, app=celery_app)
    if result is None:
        return {"state": "unknown", "total": 0, "completed": 0, "failed": 0}
    completed = sum(child.successful() for child in result.results)
    failed = sum(child.failed() for child in result.results)
    state = "failed" if failed else "completed" if completed == len(result.results) else "processing"
    return {"state": state, "total": len(result.results), "completed": completed, "failed": failed}
