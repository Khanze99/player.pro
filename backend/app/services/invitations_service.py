"""Одно приглашение в организацию и команды; применяется целиком на OTP verify."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import authz
from app.models.enums import STAFF_ROLES, GlobalRole, InvitationStatus, TeamRole
from app.models.invitation import Invitation, InvitationTeam
from app.models.organization import Organization
from app.models.team import Team, TeamMembership
from app.models.user import User
from app.schemas.organization import InvitationCreateIn
from app.services import availability_service, notify_service, teams_service, users_service
from app.services.auth_service import _find_user, normalize_identifier
from app.services.notify_service import NotifyError

logger = logging.getLogger(__name__)


async def notify_invitee(kind: str, identifier: str, org_name: str, team_name: str | None = None) -> None:
    """Best-effort: ошибка доставки не отменяет приглашение, действующее и без письма."""
    try:
        await notify_service.get_notifier(kind).send_invite(identifier, org_name, team_name)
    except NotifyError:
        logger.warning("Не удалось уведомить приглашённого; приглашение сохранено")


async def _target_teams(db: AsyncSession, org_id: uuid.UUID, team_ids: list[uuid.UUID]) -> list[Team]:
    if not team_ids:
        return []
    rows = await db.scalars(
        select(Team).where(Team.id.in_(team_ids), Team.org_id == org_id).with_for_update(read=True)
    )
    by_id = {team.id: team for team in rows}
    if len(by_id) != len(team_ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Команда не найдена")
    return [by_id[team_id] for team_id in team_ids]


async def create_invitation(db: AsyncSession, sender: User, data: InvitationCreateIn) -> Invitation:
    await authz.require_invitation_sender(
        db, sender, data.team_ids, global_role=data.global_role, team_role=data.team_role
    )
    kind, value = normalize_identifier(data.identifier)
    teams = await _target_teams(db, sender.org_id, data.team_ids)
    existing_user = await _find_user(db, kind, value)
    if existing_user is not None:
        await db.refresh(existing_user, with_for_update=True)
        if existing_user.org_id not in (None, sender.org_id):
            raise HTTPException(status_code=409, detail="Пользователь состоит в другой организации")
        await authz.require_invitation_recipient(
            db,
            sender,
            existing_user,
            team_ids=data.team_ids,
            global_role=data.global_role,
            team_role=data.team_role,
        )
        if data.team_role is not None:
            await teams_service.ensure_single_role_category(
                db, existing_user.id, data.team_role, exclude_team_ids=tuple(data.team_ids)
            )

    # Сериализуем замену даже для ещё не существующего аккаунта: две параллельные
    # отправки не должны оставлять два pending-приглашения одного адреса в организации.
    org = await db.scalar(select(Organization).where(Organization.id == sender.org_id).with_for_update())
    await _revoke_previous(db, value, sender)
    invitation = Invitation(
        identifier=value,
        name=data.name or None,
        org_id=sender.org_id,
        global_role=data.global_role,
        team_role=data.team_role,
        teams=[InvitationTeam(team_id=team.id) for team in teams],
        invited_by=sender.id,
        expires_at=datetime.now(UTC) + timedelta(days=settings.invite_ttl_days),
    )
    db.add(invitation)
    org_name = org.name
    team_names = " / ".join(team.name for team in teams) or None
    await db.commit()
    await db.refresh(invitation)
    await notify_invitee(kind, value, org_name, team_names)
    return invitation


async def _revoke_previous(db: AsyncSession, identifier: str, sender: User) -> None:
    prior = await db.scalars(
        select(Invitation)
        .where(
            Invitation.identifier == identifier,
            Invitation.org_id == sender.org_id,
            Invitation.status == InvitationStatus.pending,
        )
        .with_for_update()
    )
    for invitation in prior:
        if invitation.expires_at > datetime.now(UTC):
            try:
                await authz.require_invitation_sender(
                    db,
                    sender,
                    invitation.team_ids,
                    global_role=invitation.global_role,
                    team_role=invitation.team_role,
                )
            except HTTPException as exc:
                if exc.status_code not in (403, 404):
                    raise
                raise HTTPException(
                    status_code=409, detail="Заменить это приглашение может только администратор"
                ) from exc
        invitation.status = InvitationStatus.revoked


async def _can_consume(db: AsyncSession, user: User, invitation: Invitation) -> bool:
    if user.org_id not in (None, invitation.org_id):
        return False
    sender = await db.get(User, invitation.invited_by, populate_existing=True)
    if sender is None or sender.org_id != invitation.org_id:
        return False
    try:
        await authz.require_invitation_sender(
            db,
            sender,
            invitation.team_ids,
            global_role=invitation.global_role,
            team_role=invitation.team_role,
        )
        await authz.require_invitation_recipient(
            db,
            sender,
            user,
            team_ids=invitation.team_ids,
            global_role=invitation.global_role,
            team_role=invitation.team_role,
        )
    except HTTPException as exc:
        if exc.status_code not in (403, 404):
            raise
        return False
    team_ids = invitation.team_ids
    if not team_ids:
        return True
    if invitation.team_role is None:
        return False
    if len(team_ids) > 1 and (
        invitation.global_role != GlobalRole.staff or invitation.team_role not in STAFF_ROLES
    ):
        return False
    try:
        await _target_teams(db, invitation.org_id, team_ids)
    except HTTPException as exc:
        if exc.status_code != status.HTTP_404_NOT_FOUND:
            raise
        return False
    return not await teams_service.has_role_category_conflict(
        db, user.id, invitation.team_role, exclude_team_ids=tuple(team_ids)
    )


async def consume_for_user(db: AsyncSession, user: User) -> None:
    """Весь набор либо применяется в транзакции verify_otp, либо остаётся pending."""
    identifiers = [value for value in (user.email, user.phone) if value]
    if not identifiers:
        return
    # Фиксируем изменения auth до обновления объекта; блокировка пользователя
    # сериализует одновременные входы с разных устройств и вставки членств.
    await db.flush()
    await db.refresh(user, with_for_update=True)
    invitation = await db.scalar(
        select(Invitation)
        .where(Invitation.identifier.in_(identifiers), Invitation.status == InvitationStatus.pending)
        .order_by(Invitation.created_at.desc(), Invitation.id.desc())
        .limit(1)
        .with_for_update()
    )
    if invitation is None:
        return
    now = datetime.now(UTC)
    expires_at = (
        invitation.expires_at.replace(tzinfo=UTC)
        if invitation.expires_at.tzinfo is None
        else invitation.expires_at
    )
    if expires_at <= now:
        invitation.status = InvitationStatus.expired
        return
    if not await _can_consume(db, user, invitation):
        return
    await _apply_invitation(db, user, invitation)
    invitation.status = InvitationStatus.accepted
    invitation.accepted_at = now


async def _apply_invitation(db: AsyncSession, user: User, invitation: Invitation) -> None:
    user.org_id = invitation.org_id
    user.global_role = invitation.global_role
    if invitation.name and not (user.last_name or user.first_name):
        user.last_name, user.first_name, user.middle_name = users_service.split_full_name(invitation.name)
    for team_id in invitation.team_ids:
        existing = await db.get(TeamMembership, (user.id, team_id))
        if existing is None:
            db.add(TeamMembership(user_id=user.id, team_id=team_id, team_role=invitation.team_role))
        else:
            existing.team_role = invitation.team_role
    if invitation.team_ids and invitation.team_role == TeamRole.athlete:
        await db.flush()
        await availability_service.initialize_athlete(db, user)
