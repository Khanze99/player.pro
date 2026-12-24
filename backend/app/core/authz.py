"""Authz-слой: все правила доступа в одном месте (раздел 2 ТЗ), без RLS в БД.

Матрица (2.4): athlete — только свои данные; штаб — данные
своей команды; admin — вся организация.
"""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement

from app.core.actors import SystemAdminActor
from app.models.appointments import Appointment, AppointmentSlot, AppointmentSlotTeam
from app.models.enums import (
    COACH_ROLES,
    GLOBAL_ROLE_FOR,
    MEDICAL_ROLES,
    STAFF_ROLES,
    ConsentAudience,
    ConsentScope,
    GlobalRole,
    TeamRole,
    UserStatus,
)
from app.models.event import Event
from app.models.invitation import Invitation
from app.models.system_admin import SystemAdmin
from app.models.team import Team, TeamMembership
from app.models.user import User
from app.models.workout import Workout, WorkoutSession


def _forbidden(detail: str = "Недостаточно прав") -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def is_org_admin(user: User | SystemAdminActor, org_id: uuid.UUID | None = None) -> bool:
    if isinstance(user, SystemAdminActor):
        return org_id is None or user.org_id == org_id
    if user.global_role != GlobalRole.admin or user.org_id is None:
        return False
    return org_id is None or user.org_id == org_id


def require_system_admin(admin: SystemAdmin) -> None:
    if not isinstance(admin, SystemAdmin) or admin.username != "root" or not admin.is_active:
        raise _forbidden("Нет доступа к технической консоли")


async def get_team(db: AsyncSession, team_id: uuid.UUID) -> Team:
    team = await db.get(Team, team_id)
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Команда не найдена")
    return team


async def get_team_role(db: AsyncSession, user_id: uuid.UUID, team_id: uuid.UUID) -> TeamRole | None:
    row = await db.execute(
        select(TeamMembership.team_role).where(
            TeamMembership.user_id == user_id, TeamMembership.team_id == team_id
        )
    )
    role = row.scalar_one_or_none()
    return TeamRole(role) if role else None


async def require_team_role(
    db: AsyncSession, user: User, team_id: uuid.UUID, allowed: set[TeamRole]
) -> TeamRole | None:
    """Доступ, если у пользователя одна из ролей в команде; admin организации — всегда."""
    team = await get_team(db, team_id)
    if is_org_admin(user, team.org_id):
        return None
    role = await get_team_role(db, user.id, team_id)
    if role is None or role not in allowed:
        raise _forbidden()
    return role


async def require_team_member(db: AsyncSession, user: User, team_id: uuid.UUID) -> TeamRole | None:
    return await require_team_role(db, user, team_id, set(TeamRole))


async def require_team_staff(db: AsyncSession, user: User, team_id: uuid.UUID) -> TeamRole | None:
    return await require_team_role(db, user, team_id, STAFF_ROLES)


def active_team_staff_scope(
    viewer_id: uuid.UUID | ColumnElement,
    athlete_id: uuid.UUID | ColumnElement,
    team_id: uuid.UUID | ColumnElement,
) -> ColumnElement[bool]:
    """Current same-tenant staff/athlete membership, including notification reads."""
    staff = TeamMembership.__table__.alias("scope_staff")
    athlete = TeamMembership.__table__.alias("scope_athlete")
    viewer = User.__table__.alias("scope_viewer")
    target = User.__table__.alias("scope_target")
    team = Team.__table__.alias("scope_team")
    return (
        select(staff.c.user_id)
        .select_from(
            staff.join(athlete, athlete.c.team_id == staff.c.team_id)
            .join(team, team.c.id == staff.c.team_id)
            .join(viewer, viewer.c.id == staff.c.user_id)
            .join(target, target.c.id == athlete.c.user_id)
        )
        .where(
            staff.c.user_id == viewer_id,
            athlete.c.user_id == athlete_id,
            team.c.id == team_id,
            staff.c.team_role.in_(STAFF_ROLES),
            athlete.c.team_role == TeamRole.athlete,
            viewer.c.status == UserStatus.active,
            target.c.status == UserStatus.active,
            viewer.c.org_id == team.c.org_id,
            target.c.org_id == team.c.org_id,
            viewer.c.id != target.c.id,
        )
        .exists()
    )


async def require_team_coach(db: AsyncSession, user: User, team_id: uuid.UUID) -> TeamRole | None:
    return await require_team_role(db, user, team_id, COACH_ROLES)


async def require_org_admin(user: User) -> None:
    if not is_org_admin(user):
        raise _forbidden("Требуется роль администратора организации")


def invitation_recipient_clause(user: User) -> ColumnElement[bool]:
    """Привязанный получатель либо подтверждённый контакт старого приглашения."""
    identifiers = []
    if user.email and user.email_verified:
        identifiers.append(user.email)
    if user.phone and user.phone_verified:
        identifiers.append(user.phone)
    return or_(
        Invitation.recipient_user_id == user.id,
        and_(Invitation.recipient_user_id.is_(None), Invitation.identifier.in_(identifiers)),
    )


async def require_invitation_sender(
    db: AsyncSession,
    sender: User | SystemAdminActor,
    team_ids: list[uuid.UUID],
    *,
    global_role: GlobalRole,
    team_role: TeamRole | None,
) -> None:
    """Тренеры набирают игроков/штаб только в свои команды своей организации."""
    if is_org_admin(sender):
        return
    if (
        sender.org_id is None
        or sender.global_role != GlobalRole.staff
        or not team_ids
        or team_role is None
        or team_role == TeamRole.head_coach
        or GLOBAL_ROLE_FOR.get(team_role) != global_role
    ):
        raise _forbidden("Приглашения доступны администратору и тренерам своих команд")
    managed_ids = set(
        await db.scalars(
            select(TeamMembership.team_id)
            .join(Team, Team.id == TeamMembership.team_id)
            .where(
                TeamMembership.user_id == sender.id,
                TeamMembership.team_role.in_(COACH_ROLES),
                TeamMembership.team_id.in_(team_ids),
                Team.org_id == sender.org_id,
            )
        )
    )
    if set(team_ids) != managed_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Команда не найдена")


async def require_invitation_recipient(
    db: AsyncSession,
    sender: User | SystemAdminActor,
    recipient: User,
    *,
    team_ids: list[uuid.UUID],
    global_role: GlobalRole,
    team_role: TeamRole | None,
) -> None:
    """Инвайт от тренера не служит обходом назначения/снятия ролей."""
    if is_org_admin(sender):
        return
    if recipient.global_role == GlobalRole.admin or (
        recipient.org_id is not None and recipient.global_role != global_role
    ):
        raise _forbidden("Изменять существующие роли может только администратор")
    roles = await db.scalars(
        select(TeamMembership.team_role).where(
            TeamMembership.user_id == recipient.id, TeamMembership.team_id.in_(team_ids)
        )
    )
    if any(role != team_role for role in roles):
        raise _forbidden("Изменять существующие роли может только администратор")


async def require_org_admin_for_teams(db: AsyncSession, user: User, *team_ids: uuid.UUID) -> list[Team]:
    """Admin организации, и каждая из команд — его собственной организации.

    Для перевода игрока между командами (docs/plan-player-transfer.md): без сверки
    org_id у ОБЕИХ команд админ одной организации мог бы перевести игрока в команду
    чужой организации (IDOR — утечка игрока в чужой тенант). 404, а не 403, на чужую
    команду — не подтверждаем даже её существование.
    """
    await require_org_admin(user)
    teams = []
    for team_id in team_ids:
        team = await get_team(db, team_id)
        if team.org_id != user.org_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Команда не найдена")
        teams.append(team)
    return teams


async def _shared_team_staff_role(
    db: AsyncSession, viewer_id: uuid.UUID, athlete_id: uuid.UUID
) -> TeamRole | None:
    """Роль viewer'а (staff) в какой-либо команде, где athlete состоит как athlete."""
    viewer_tm = TeamMembership.__table__.alias("viewer_tm")
    athlete_tm = TeamMembership.__table__.alias("athlete_tm")
    row = await db.execute(
        select(viewer_tm.c.team_role)
        .select_from(viewer_tm.join(athlete_tm, viewer_tm.c.team_id == athlete_tm.c.team_id))
        .where(
            viewer_tm.c.user_id == viewer_id,
            athlete_tm.c.user_id == athlete_id,
            viewer_tm.c.team_role.in_([r.value for r in STAFF_ROLES]),
        )
        .limit(1)
    )
    role = row.scalar_one_or_none()
    return TeamRole(role) if role else None


async def ensure_can_view_athlete(db: AsyncSession, viewer: User, athlete_id: uuid.UUID) -> None:
    """Свои данные — всегда; staff — по общей команде; admin — по организации."""
    if viewer.id == athlete_id:
        return
    athlete = await db.get(User, athlete_id)
    if athlete is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Игрок не найден")
    if is_org_admin(viewer, athlete.org_id):
        return
    if await _shared_team_staff_role(db, viewer.id, athlete_id) is not None:
        return
    raise _forbidden()


async def require_team_athlete_reader(
    db: AsyncSession, viewer: User, team_id: uuid.UUID, athlete_id: uuid.UUID
) -> tuple[Team, TeamMembership]:
    """Штаб команды и администратор организации читают отчёт активного игрока этой команды."""
    team = await get_team(db, team_id)
    if viewer.org_id != team.org_id:
        raise HTTPException(status_code=404, detail="Команда не найдена")
    await require_team_staff(db, viewer, team_id)
    athlete = await db.scalar(
        select(TeamMembership)
        .join(User, TeamMembership.user_id == User.id)
        .where(
            User.id == athlete_id,
            User.org_id == team.org_id,
            User.status == "active",
            TeamMembership.team_id == team.id,
            TeamMembership.team_role == TeamRole.athlete,
        )
    )
    if athlete is None:
        raise HTTPException(status_code=404, detail="Игрок не найден в команде")
    return team, athlete


async def can_view_team_cycle(db: AsyncSession, viewer: User, team: Team, athlete_id: uuid.UUID) -> bool:
    """Опциональный слой после require_team_athlete_reader: роль именно выбранной команды.

    Админство само по себе не открывает цикл; отказ не блокирует обычную аналитику.
    """
    if viewer.org_id != team.org_id:
        return False
    role = await get_team_role(db, viewer.id, team.id)
    if role not in STAFF_ROLES:
        return False
    required = ConsentAudience.medic if role in MEDICAL_ROLES else ConsentAudience.coach
    # Как в ensure_can_view_sensitive: локальный импорт избегает цикла сервисов с authz.
    from app.services import consent_service

    return await consent_service.covers(db, athlete_id, ConsentScope.cycle, required)


async def shared_team_staff_role(
    db: AsyncSession, viewer_id: uuid.UUID, athlete_id: uuid.UUID
) -> TeamRole | None:
    """Публичная обёртка: роутам нужно знать роль, чтобы выбрать витрину данных."""
    return await _shared_team_staff_role(db, viewer_id, athlete_id)


async def _shares_any_team(db: AsyncSession, a_id: uuid.UUID, b_id: uuid.UUID) -> bool:
    """Есть ли у двух пользователей общая команда — в любых ролях, в любую сторону."""
    a_tm = TeamMembership.__table__.alias("a_tm")
    b_tm = TeamMembership.__table__.alias("b_tm")
    row = await db.execute(
        select(a_tm.c.team_id)
        .select_from(a_tm.join(b_tm, a_tm.c.team_id == b_tm.c.team_id))
        .where(a_tm.c.user_id == a_id, b_tm.c.user_id == b_id)
        .limit(1)
    )
    return row.first() is not None


def can_upload_avatars(actor: User, team: Team, role: TeamRole | None) -> bool:
    return actor.org_id == team.org_id and (is_org_admin(actor, team.org_id) or role in COACH_ROLES)


async def require_avatar_target(
    db: AsyncSession,
    actor: User | SystemAdmin,
    athlete_id: uuid.UUID,
    *,
    team_id: uuid.UUID | None = None,
    org_id: uuid.UUID | None = None,
) -> User:
    """Тренер — его команда, admin — команда его клуба, root — выбранная организация."""
    if isinstance(actor, SystemAdmin):
        require_system_admin(actor)
        if org_id is None:
            raise _forbidden()
    else:
        if team_id is None or actor.org_id is None:
            raise _forbidden()
        team = await get_team(db, team_id)
        if not can_upload_avatars(actor, team, await get_team_role(db, actor.id, team_id)):
            raise _forbidden()
        org_id = actor.org_id

    stmt = (
        select(User)
        .join(TeamMembership, TeamMembership.user_id == User.id)
        .join(Team, Team.id == TeamMembership.team_id)
        .where(
            User.id == athlete_id,
            User.org_id == org_id,
            User.status == UserStatus.active,
            Team.org_id == org_id,
            TeamMembership.team_role == TeamRole.athlete,
        )
    )
    if team_id is not None:
        stmt = stmt.where(Team.id == team_id)
    target = await db.scalar(stmt.limit(1).with_for_update(of=(User, TeamMembership)))
    if target is None:
        raise HTTPException(status_code=404, detail="Спортсмен не найден в составе")
    return target


async def ensure_can_view_user_avatar(db: AsyncSession, viewer: User, target_id: uuid.UUID) -> None:
    """Аватар видят: сам человек, admin своей организации, любой одноклубник.

    Шире, чем ensure_can_view_athlete (тот — только staff над athlete): игроку
    нормально видеть лицо тренера, а тренеру — лицо коллеги-врача.
    """
    if viewer.id == target_id:
        return
    target = await db.get(User, target_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Пользователь не найден")
    if viewer.org_id is None or viewer.org_id != target.org_id:
        raise _forbidden()
    if is_org_admin(viewer, target.org_id):
        return
    if await _shares_any_team(db, viewer.id, target_id):
        return
    raise _forbidden()


async def ensure_can_view_body_metrics(db: AsyncSession, viewer: User, athlete_id: uuid.UUID) -> None:
    """Рост, вес, ИМТ и цель: себе и штабу общей команды, без отдельного согласия.

    Роль admin сама по себе не открывает антропометрию.
    """
    if viewer.id == athlete_id:
        return
    await ensure_can_view_athlete(db, viewer, athlete_id)
    if await _shared_team_staff_role(db, viewer.id, athlete_id) is None:
        raise _sensitive_forbidden()


async def ensure_can_view_sensitive(
    db: AsyncSession, viewer: User, athlete_id: uuid.UUID, scope: ConsentScope
) -> None:
    """Спецкатегории персданных (цикл, питание, состав тела) — 152-ФЗ, ст. 10.

    Отличия от ensure_can_view_athlete, каждое — сознательное:
      · доступ даёт не роль, а согласие самого игрока;
      · admin НЕ проходит: админ организации это менеджер клуба, а не медработник;
      · medic и coach разведены — открыть врачу не значит открыть тренеру.

    Формулировка ошибки одинакова для «нет согласия» и «нет данных»: иначе тренер
    видел бы, кто согласия не дал, и согласие перестало бы быть добровольным.
    """
    if viewer.id == athlete_id:
        return

    athlete = await db.get(User, athlete_id)
    if athlete is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Игрок не найден")

    role = await _shared_team_staff_role(db, viewer.id, athlete_id)
    if role is None:
        raise _sensitive_forbidden()

    required = ConsentAudience.medic if role in MEDICAL_ROLES else ConsentAudience.coach

    # Импорт здесь: authz грузится раньше сервисов, циклический импорт на модульном уровне
    from app.services import consent_service

    if not await consent_service.covers(db, athlete_id, scope, required):
        raise _sensitive_forbidden()


def _sensitive_forbidden() -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Данные недоступны")


async def ensure_can_manage_medical_exams(db: AsyncSession, viewer: User, athlete_id: uuid.UUID) -> None:
    """УМО/ТМО (docs/plan-medical-exams.md) — пишет только медицинский штаб.

    Admin НЕ проходит — тот же принцип, что в ensure_can_view_sensitive: админ
    организации это менеджер клуба, а не медработник. Тренерский штаб тоже не
    пишет, хотя видит (ensure_can_view_athlete на чтение).
    """
    athlete = await db.get(User, athlete_id)
    if athlete is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Игрок не найден")
    role = await _shared_team_staff_role(db, viewer.id, athlete_id)
    if role not in MEDICAL_ROLES:
        raise _forbidden()


def can_write_diagnosis(roles: set[TeamRole]) -> bool:
    """Диагноз в доступности вносит врач общей команды."""
    return TeamRole.medic in roles


async def availability_roles(db: AsyncSession, viewer: User, athlete_id: uuid.UUID) -> set[TeamRole]:
    """Explicit tenant and athlete-membership checks; never pick an arbitrary shared role."""
    athlete = await db.get(User, athlete_id)
    if athlete is None or (viewer.id != athlete_id and viewer.org_id != athlete.org_id):
        raise HTTPException(status_code=404, detail="Игрок не найден")
    viewer_tm = TeamMembership.__table__.alias("availability_viewer")
    athlete_tm = TeamMembership.__table__.alias("availability_athlete")
    roles = await db.scalars(
        select(viewer_tm.c.team_role)
        .join(athlete_tm, viewer_tm.c.team_id == athlete_tm.c.team_id)
        .join(Team, Team.id == athlete_tm.c.team_id)
        .where(
            viewer_tm.c.user_id == viewer.id,
            athlete_tm.c.user_id == athlete_id,
            athlete_tm.c.team_role == TeamRole.athlete,
            Team.org_id == athlete.org_id,
            viewer_tm.c.team_role.in_([r.value for r in STAFF_ROLES]),
        )
    )
    result = {TeamRole(role) for role in roles}
    if not result and viewer.id != athlete_id and not is_org_admin(viewer, athlete.org_id):
        raise _forbidden()
    return result


async def ensure_can_manage_athlete_status(db: AsyncSession, viewer: User, athlete_id: uuid.UUID) -> None:
    """Статусы доступности/травмы: medic — CRUD, coach/head_coach — запись статуса, admin — да."""
    athlete = await db.get(User, athlete_id)
    if athlete is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Игрок не найден")
    if is_org_admin(viewer, athlete.org_id):
        return
    role = await _shared_team_staff_role(db, viewer.id, athlete_id)
    if role in STAFF_ROLES:
        return
    raise _forbidden()


async def ensure_can_manage_season_stats(db: AsyncSession, viewer: User, athlete_id: uuid.UUID) -> None:
    """Статистика по сезонам (docs/plan-player-season-stats.md) — тренерская/
    скаутинговая область, не медицинская: пишет тренерский штаб команды
    игрока или admin организации, не medic и не сам игрок (читает — ensure_
    can_view_athlete, тот уже разрешает ровно нужный набор)."""
    athlete = await db.get(User, athlete_id)
    if athlete is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Игрок не найден")
    if is_org_admin(viewer, athlete.org_id):
        return
    role = await _shared_team_staff_role(db, viewer.id, athlete_id)
    if role in COACH_ROLES:
        return
    raise _forbidden()


# ---------------------------------------------------------------- тренировки
# В дневнике тренера отдельно доступна сводка выполненных подходов.
# Полные шаблоны и личные сессии (docs/plan-workout-builder.md): только
# владелец, роли и команды доступа не дают. Исключение, этап 2 плана: список
# упражнений командного события и выполнения по нему. Их видит команда события
# (штаб и назначенные игроки), правят тренеры команды, выполнения игроков читает
# штаб. Чужое отвечает 404, как в дневнике питания: не раскрываем, что id существует.


def _workout_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Тренировка не найдена")


async def require_workout_owner(db: AsyncSession, user: User, workout_id: uuid.UUID) -> Workout:
    workout = await db.get(Workout, workout_id)
    if workout is None or workout.owner_id != user.id:
        raise _workout_not_found()
    return workout


async def require_session_owner(db: AsyncSession, user: User, session_id: uuid.UUID) -> WorkoutSession:
    session = await db.get(WorkoutSession, session_id)
    if session is None or session.athlete_id != user.id:
        raise _workout_not_found()
    return session


def is_workout_assigned(event: Event, athlete_id: uuid.UUID) -> bool:
    """Упражнения командного события назначены игроку: всем (назначений нет) или ему."""
    ids = event.workout_athlete_ids
    return not ids or athlete_id in ids


async def _team_event_of_plan(db: AsyncSession, workout: Workout) -> Event | None:
    """Командное событие, на котором стоит этот список. У шаблона его нет никогда."""
    if workout.is_template:
        return None
    return await db.scalar(
        select(Event).where(Event.workout_id == workout.id, Event.team_id.is_not(None)).limit(1)
    )


async def _team_role_or_admin(db: AsyncSession, user: User, team_id: uuid.UUID) -> TeamRole | str | None:
    """Роль в команде; "admin" для админа организации команды (как require_team_role)."""
    team = await db.get(Team, team_id)
    if team is not None and is_org_admin(user, team.org_id):
        return "admin"
    return await get_team_role(db, user.id, team_id)


async def require_event_plan_reader(db: AsyncSession, user: User, workout_id: uuid.UUID) -> Workout:
    """Шаблон и личный список читает владелец. Список командного события: штаб
    команды и игроки, которым упражнения назначены, авторство тут не в счёт."""
    workout = await db.get(Workout, workout_id)
    if workout is None:
        raise _workout_not_found()
    event = await _team_event_of_plan(db, workout)
    # Список командного события решает только роль в команде: автор, которого
    # убрали из команды, доступ теряет
    if event is None:
        if workout.owner_id == user.id:
            return workout
    else:
        role = await _team_role_or_admin(db, user, event.team_id)
        if role == "admin" or role in STAFF_ROLES:
            return workout
        if role == TeamRole.athlete and is_workout_assigned(event, user.id):
            return workout
    raise _workout_not_found()


async def require_event_plan_writer(db: AsyncSession, user: User, workout_id: uuid.UUID) -> Workout:
    """Шаблон и личный список правит владелец, список командного события тренеры
    его команды (те же, кто правит само событие). Игроки и врач только читают."""
    workout = await db.get(Workout, workout_id)
    if workout is None:
        raise _workout_not_found()
    event = await _team_event_of_plan(db, workout)
    if event is None:
        if workout.owner_id == user.id:
            return workout
    else:
        role = await _team_role_or_admin(db, user, event.team_id)
        if role == "admin" or role in COACH_ROLES:
            return workout
    raise _workout_not_found()


async def require_session_reader(db: AsyncSession, user: User, session_id: uuid.UUID) -> WorkoutSession:
    """Выполнение читает владелец, а выполнение командного события ещё штаб его
    команды. Личные тренировки игрока штаб не видит: у их события нет команды."""
    session = await db.get(WorkoutSession, session_id)
    if session is None:
        raise _workout_not_found()
    if session.athlete_id == user.id:
        return session
    event = await db.get(Event, session.event_id) if session.event_id is not None else None
    if event is not None and event.team_id is not None:
        role = await _team_role_or_admin(db, user, event.team_id)
        if role == "admin" or role in STAFF_ROLES:
            return session
    raise _workout_not_found()


async def require_event_executor(db: AsyncSession, user: User, event_id: uuid.UUID) -> Event:
    """Кто может начать тренировку по событию: личное начинает автор, командное
    игрок этой команды, которому назначены упражнения. Штаб командное не выполняет."""
    event = await db.get(Event, event_id)
    if event is None:
        raise _workout_not_found()
    if event.team_id is None:
        if event.created_by == user.id:
            return event
    elif await get_team_role(db, user.id, event.team_id) == TeamRole.athlete and is_workout_assigned(
        event, user.id
    ):
        return event
    raise _workout_not_found()


async def require_team_event_staff(db: AsyncSession, user: User, event: Event) -> None:
    """Результаты игроков по командному событию: штаб его команды, чужое 404."""
    if event.team_id is not None:
        role = await _team_role_or_admin(db, user, event.team_id)
        if role == "admin" or role in STAFF_ROLES:
            return
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Событие не найдено")


async def appointment_teams(db: AsyncSession, user: User, roles: set[TeamRole]) -> dict[uuid.UUID, str]:
    """Только реальные назначения. Администратор без назначения не принимает."""
    if user.org_id is None or user.status != UserStatus.active:
        return {}
    rows = await db.execute(
        select(Team.id, Team.name)
        .join(TeamMembership)
        .where(
            Team.org_id == user.org_id,
            TeamMembership.user_id == user.id,
            TeamMembership.team_role.in_(roles),
        )
        .order_by(Team.name)
    )
    return dict(rows.all())


def appointment_roles(athlete_id):
    """Коррелированный запрос по окну. Роль действительна только для общей команды."""
    staff = aliased(TeamMembership)
    player = aliased(TeamMembership)
    specialist = aliased(User)
    athlete = aliased(User)
    return (
        select(staff.team_role)
        .select_from(AppointmentSlotTeam)
        .join(Team, Team.id == AppointmentSlotTeam.team_id)
        .join(staff, staff.team_id == Team.id)
        .join(player, player.team_id == Team.id)
        .join(specialist, specialist.id == staff.user_id)
        .join(athlete, athlete.id == player.user_id)
        .where(
            AppointmentSlotTeam.slot_id == AppointmentSlot.id,
            Team.org_id == AppointmentSlot.org_id,
            specialist.org_id == Team.org_id,
            athlete.org_id == Team.org_id,
            specialist.status == UserStatus.active,
            athlete.status == UserStatus.active,
            staff.user_id == AppointmentSlot.specialist_id,
            staff.team_role.in_(STAFF_ROLES),
            player.user_id == athlete_id,
            player.team_role == TeamRole.athlete,
            player.user_id != staff.user_id,
        )
        .correlate(AppointmentSlot, Appointment)
    )


async def require_active_team_staff_for_athlete(
    db: AsyncSession, viewer: User, team_id: uuid.UUID, athlete_id: uuid.UUID
) -> None:
    if not await db.scalar(select(active_team_staff_scope(viewer.id, athlete_id, team_id))):
        raise _forbidden()
