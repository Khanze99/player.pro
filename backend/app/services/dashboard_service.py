"""Тренерский дашборд: Squad Status, командная сводка, травмы (раздел 3.2 ТЗ).

Читает предрасчитанную DailyMetric — дашборд до ~40 игроков за < 2 с (НФТ).
Все запросы батчевые по составу: N+1 недопустим, иначе НФТ не держится.
"""

import uuid
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.config import settings
from app.core import authz
from app.core import calculations as calc
from app.core.birthdays import is_birthday_on
from app.models.consent import DataConsent
from app.models.cycle import CycleLog
from app.models.daily_comment import DailyComment
from app.models.enums import (
    STAFF_ROLES,
    AttendanceStatus,
    AvailabilityStatus,
    ConsentAudience,
    ConsentScope,
    InjuryStatus,
    PolicyConsentKind,
    TeamRole,
    UserStatus,
)
from app.models.event import Attendance, Event
from app.models.injury import InjuryRecord
from app.models.metric import DailyMetric
from app.models.organization import Organization
from app.models.pain_point import PainPoint
from app.models.policy_consent import PolicyConsent
from app.models.rpe import RpeEntry
from app.models.team import Team, TeamMembership
from app.models.user import AthleteProfile, User, display_name
from app.models.wellness import WellnessEntry
from app.schemas.dashboard import (
    DailyCommentOut,
    DashboardEventOut,
    InjuryHotspotOut,
    MetricGaugeOut,
    SquadPlayerOut,
    SquadRestrictionOut,
    SquadStatusOut,
    TeamAlertOut,
    TeamInjuriesOut,
    TeamInjuryOut,
    TeamSummaryOut,
    WellnessReportOut,
)
from app.services import audit_service, availability_service, avatar_service

LOAD_WINDOW_DAYS = 7
INJURY_WINDOW_DAYS = 90
EVENTS_LIMIT = 5
PAIN_THRESHOLD = 7  # soreness >= 7 считаем «есть боль» для утреннего отчёта


async def local_today(db: AsyncSession, team_id: uuid.UUID) -> date:
    timezone = await db.scalar(
        select(Organization.timezone).join(Team, Team.org_id == Organization.id).where(Team.id == team_id)
    )
    return datetime.now(UTC).astimezone(ZoneInfo(timezone or "UTC")).date()


async def _team_athletes(db: AsyncSession, team_id: uuid.UUID) -> list[tuple[uuid.UUID, str, str | None]]:
    rows = await db.execute(
        select(User.id, User.last_name, User.first_name, User.avatar_path)
        .join(TeamMembership, TeamMembership.user_id == User.id)
        .where(TeamMembership.team_id == team_id, TeamMembership.team_role == TeamRole.athlete)
        .order_by(User.last_name, User.first_name)
    )
    return [(uid, display_name(last, first), path) for uid, last, first, path in rows]


async def _current_availability(
    db: AsyncSession, athlete_ids: list[uuid.UUID], day: date
) -> dict[uuid.UUID, AvailabilityStatus]:
    timelines = await availability_service.load_timelines(db, athlete_ids)
    return {key: value for key, timeline in timelines.items() if (value := timeline.status(day)) is not None}


async def _active_injuries(
    db: AsyncSession, athlete_ids: list[uuid.UUID], day: date, today: date
) -> set[uuid.UUID]:
    active = InjuryRecord.status == InjuryStatus.active
    if day < today:
        # У уже закрытой травмы учитываем период до даты возвращения.
        active = (InjuryRecord.start_date <= day) & (
            (InjuryRecord.end_date > day) | (InjuryRecord.end_date.is_(None) & active)
        )
    rows = await db.execute(
        select(InjuryRecord.athlete_id.distinct()).where(InjuryRecord.athlete_id.in_(athlete_ids), active)
    )
    return set(rows.scalars())


async def _pain_marked_today(db: AsyncSession, athlete_ids: list[uuid.UUID], day: date) -> set[uuid.UUID]:
    """Кто отметил хоть одну точку на карте боли сегодня, независимо от того,
    оформлена ли она как InjuryRecord (_active_injuries выше: другой, более
    формальный источник)."""
    rows = await db.execute(
        select(WellnessEntry.athlete_id.distinct())
        .join(PainPoint, PainPoint.entry_id == WellnessEntry.id)
        .where(WellnessEntry.athlete_id.in_(athlete_ids), WellnessEntry.date == day)
    )
    return set(rows.scalars())


async def _on_period_today(db: AsyncSession, athlete_ids: list[uuid.UUID], day: date) -> set[uuid.UUID]:
    """Кто сегодня отметил у себя месячные — пользователю дать знать об этом в
    составе. Согласие уровня coach — иначе не входит в множество (выглядит как
    игрок без данных, тот же принцип, что у остальных спецкатегорий). Один
    батч-запрос с join — без N+1, в отличие от `_on_period_today` до упрощения
    цикла (там фаза считалась отдельным вызовом на каждого)."""
    rows = await db.execute(
        select(CycleLog.athlete_id)
        .join(
            DataConsent,
            (DataConsent.athlete_id == CycleLog.athlete_id)
            & (DataConsent.scope == ConsentScope.cycle)
            & (DataConsent.audience == ConsentAudience.coach)
            & (DataConsent.revoked_at.is_(None))
            & (DataConsent.policy_version == settings.consent_policy_version),
        )
        .where(CycleLog.athlete_id.in_(athlete_ids), CycleLog.date == day, CycleLog.on_period.is_(True))
    )
    return set(rows.scalars())


async def _window_metrics(
    db: AsyncSession, athlete_ids: list[uuid.UUID], day: date, days: int
) -> dict[uuid.UUID, tuple[float, float | None]]:
    """Суммарная нагрузка и средний перфоманс за окно, по игрокам."""
    window_start = day - timedelta(days=days - 1)
    rows = await db.execute(
        select(
            DailyMetric.athlete_id,
            func.sum(DailyMetric.daily_load),
            func.avg(DailyMetric.daily_performance),
        )
        .where(
            DailyMetric.athlete_id.in_(athlete_ids),
            DailyMetric.date >= window_start,
            DailyMetric.date <= day,
        )
        .group_by(DailyMetric.athlete_id)
    )
    return {
        athlete_id: (float(total or 0), float(avg) if avg is not None else None)
        for athlete_id, total, avg in rows
    }


async def _restriction_access(
    db: AsyncSession, team_id: uuid.UUID, viewer: User, athlete_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    """Проверяем роль в этой команде и активное согласие одним запросом на состав."""
    if not athlete_ids:
        return set()
    allowed = await db.scalars(
        select(PolicyConsent.user_id).where(
            PolicyConsent.user_id.in_(athlete_ids),
            PolicyConsent.kind == PolicyConsentKind.health_data,
            PolicyConsent.revoked_at.is_(None),
            authz.active_team_staff_scope(viewer.id, PolicyConsent.user_id, team_id),
        )
    )
    return set(allowed)


async def squad_status(
    db: AsyncSession, team_id: uuid.UUID, day: date, *, viewer: User | None = None
) -> SquadStatusOut:
    today = await local_today(db, team_id)
    athletes = await _team_athletes(db, team_id)
    athlete_ids = [athlete_id for athlete_id, _, _ in athletes]
    if not athlete_ids:
        return SquadStatusOut(team_id=team_id, date=day, today=today, is_today=day == today, players=[])

    comments = await _daily_comments(db, team_id, day, viewer, athlete_ids) if viewer else {}
    metrics_rows = await db.execute(
        select(DailyMetric).where(DailyMetric.athlete_id.in_(athlete_ids), DailyMetric.date == day)
    )
    metrics = {m.athlete_id: m for m in metrics_rows.scalars()}

    positions_rows = await db.execute(
        select(AthleteProfile.user_id, AthleteProfile.position, AthleteProfile.birthdate, User.status)
        .join(User, User.id == AthleteProfile.user_id)
        .join(Team, Team.org_id == User.org_id)
        .where(AthleteProfile.user_id.in_(athlete_ids), Team.id == team_id)
    )
    profiles = positions_rows.all()
    positions = {user_id: position for user_id, position, _, _ in profiles}
    birthdays = {
        user_id
        for user_id, _, birthdate, user_status in profiles
        if user_status == UserStatus.active
        and birthdate is not None
        and birthdate <= today
        and is_birthday_on(birthdate, day)
    }

    timelines = await availability_service.load_timelines(db, athlete_ids)
    availability = {
        key: value for key, timeline in timelines.items() if (value := timeline.status(day)) is not None
    }
    allowed: set[uuid.UUID] = set()
    if viewer is not None:
        restricted = [key for key, status in availability.items() if status != AvailabilityStatus.full]
        allowed = await _restriction_access(db, team_id, viewer, restricted)
    injured = await _active_injuries(db, athlete_ids, day, today)
    pain_marked = await _pain_marked_today(db, athlete_ids, day)
    on_period = await _on_period_today(db, athlete_ids, day)
    window = await _window_metrics(db, athlete_ids, day, LOAD_WINDOW_DAYS)

    availability_pct = {
        athlete_id: timeline.summary(day).availability_percent for athlete_id, timeline in timelines.items()
    }

    players = []
    for athlete_id, name, path in athletes:
        active = timelines[athlete_id].active_restrictions(day) if athlete_id in allowed else []
        metric = metrics.get(athlete_id)
        load_7d, performance_7d = window.get(athlete_id, (0.0, None))
        players.append(
            SquadPlayerOut(
                daily_comments=comments.get(athlete_id),
                athlete_id=athlete_id,
                name=name,
                avatar_url=avatar_service.avatar_url(athlete_id, path),
                position=positions.get(athlete_id),
                is_birthday=athlete_id in birthdays,
                readiness=metric.readiness if metric else None,
                readiness_zone=metric.readiness_zone if metric else None,
                acwr=metric.acwr if metric else None,
                load_zone=metric.load_zone if metric else calc.NO_DATA,
                daily_load=metric.daily_load if metric else 0.0,
                load_7d=load_7d,
                performance_7d=performance_7d,
                availability=availability.get(athlete_id),
                icd10_code=next((r.icd10_code for r in active if r.direction == "medical"), None),
                restrictions=[
                    SquadRestrictionOut(direction=r.direction, status=r.status, comment=r.comment)
                    for r in active
                ],
                availability_percent=availability_pct.get(athlete_id),
                wellness_filled=bool(metric and metric.readiness is not None),
                active_injury=athlete_id in injured,
                hr_flag=bool(metric and metric.hr_flag),
                has_pain_points=athlete_id in pain_marked,
                on_period=athlete_id in on_period,
            )
        )

    # Красные — наверх: сортировка по риску
    zone_rank = {"red": 0, "yellow": 1, None: 2, "green": 3}
    players.sort(
        key=lambda p: (zone_rank.get(p.readiness_zone, 2), p.readiness if p.readiness is not None else 101)
    )
    return SquadStatusOut(team_id=team_id, date=day, today=today, is_today=day == today, players=players)


def _gauge(
    values: list[float], total: int, scale_max: float, zone_of, distribution: dict[str, int]
) -> MetricGaugeOut:
    average = calc.mean(values)
    return MetricGaugeOut(
        value=average,
        scale_max=scale_max,
        zone=zone_of(average),
        covered=len(values),
        total=total,
        distribution=distribution,
    )


async def _event_stats(
    db: AsyncSession, events: list[Event], athlete_ids: list[uuid.UUID]
) -> list[DashboardEventOut]:
    """Посещаемость и RPE по каждому событию — одним запросом на метрику."""
    if not events:
        return []
    event_ids = [event.id for event in events]

    attendance_rows = await db.execute(
        select(Attendance.event_id, Attendance.status, func.count())
        .where(Attendance.event_id.in_(event_ids))
        .group_by(Attendance.event_id, Attendance.status)
    )
    attendance: dict[uuid.UUID, dict[str, int]] = {}
    for event_id, status_value, count in attendance_rows:
        attendance.setdefault(event_id, {})[str(status_value)] = count

    rpe_rows = await db.execute(
        select(
            RpeEntry.event_id,
            func.count(),
            func.avg(RpeEntry.exertion),
            func.avg(RpeEntry.session_load),
        )
        .where(RpeEntry.event_id.in_(event_ids), RpeEntry.athlete_id.in_(athlete_ids))
        .group_by(RpeEntry.event_id)
    )
    rpe = {
        event_id: (count, float(avg_exertion), float(avg_load))
        for event_id, count, avg_exertion, avg_load in rpe_rows
    }

    result = []
    for event in events:
        counts = attendance.get(event.id, {})
        filled, avg_exertion, avg_load = rpe.get(event.id, (0, None, None))
        result.append(
            DashboardEventOut(
                id=event.id,
                type=event.type,
                title=event.title,
                planned_start=event.planned_start,
                planned_duration_min=event.planned_duration_min,
                present=counts.get(AttendanceStatus.present.value, 0),
                absent=counts.get(AttendanceStatus.absent.value, 0),
                rpe_filled=filled,
                avg_exertion=avg_exertion,
                avg_load=avg_load,
            )
        )
    return result


# Самый «дорогой» критерий дня (наибольший deficit в readiness_breakdown) даёт
# конкретную причину вместо общего low_readiness — то же самое тренер увидит в
# детальной разбивке по игроку, просто на уровне сводки команды.
LOW_READINESS_REASON: dict[str, str] = {
    "sleep_quality": "low_sleep",
    "energy": "low_energy",
    "mood": "low_mood",
    "stress": "high_stress",
    "soreness": "high_soreness",
}


def _alerts(players: list[SquadPlayerOut], weakest_by_athlete: dict[uuid.UUID, str]) -> list[TeamAlertOut]:
    """Командный отчёт: у кого что не так. Коды причин — текст подставляет клиент."""
    alerts: list[TeamAlertOut] = []
    for player in players:
        reasons: list[str] = []
        if player.readiness_zone == "red":
            weakest = weakest_by_athlete.get(player.athlete_id)
            reasons.append(LOW_READINESS_REASON.get(weakest, "low_readiness"))
        if player.load_zone == "high_risk":
            reasons.append("high_load")
        elif player.load_zone == "overreaching":
            reasons.append("rising_load")
        elif player.load_zone == "undertraining":
            reasons.append("undertraining")
        if player.active_injury:
            reasons.append("injury")
        if player.availability == AvailabilityStatus.unavailable:
            reasons.append("unavailable")
        if player.hr_flag:
            reasons.append("hr_flag")
        if not player.wellness_filled:
            reasons.append("no_survey")
        if not reasons:
            continue
        critical = {"low_readiness", "high_load", "injury", "unavailable"}
        alerts.append(
            TeamAlertOut(
                athlete_id=player.athlete_id,
                name=player.name,
                severity="risk" if critical & set(reasons) else "caution",
                reasons=reasons,
            )
        )
    alerts.sort(key=lambda a: (a.severity != "risk", -len(a.reasons), a.name))
    return alerts


async def team_summary(db: AsyncSession, team_id: uuid.UUID, day: date) -> TeamSummaryOut:
    team = await db.get(Team, team_id)
    team_name = team.name if team else ""
    squad = await squad_status(db, team_id, day)
    players = squad.players
    total = len(players)

    readiness_values = [float(p.readiness) for p in players if p.readiness is not None]
    load_values = [p.acwr for p in players if p.acwr is not None]
    performance_values = [p.performance_7d for p in players if p.performance_7d is not None]
    availability_values = [p.availability_percent for p in players if p.availability_percent is not None]

    readiness_gauge = _gauge(
        readiness_values,
        total,
        100,
        calc.readiness_zone,
        dict(Counter(p.readiness_zone or calc.NO_DATA for p in players)),
    )
    load_gauge = _gauge(
        load_values,
        total,
        2.0,
        calc.load_zone,
        dict(Counter(p.load_zone for p in players)),
    )
    performance_gauge = _gauge(
        performance_values,
        total,
        10,
        calc.performance_zone,
        dict(Counter(calc.performance_zone(p.performance_7d) for p in players)),
    )
    availability_gauge = _gauge(
        availability_values,
        total,
        100,
        calc.availability_zone,
        dict(Counter(calc.availability_zone(p.availability_percent) for p in players)),
    )

    # --- Утренний отчёт по опросам ---
    athlete_ids = [p.athlete_id for p in players]
    wellness_rows = await db.execute(
        select(WellnessEntry).where(
            WellnessEntry.athlete_id.in_(athlete_ids or [uuid.uuid4()]), WellnessEntry.date == day
        )
    )
    entries = list(wellness_rows.scalars())
    filled_ids = {entry.athlete_id for entry in entries}

    # Самый «дорогой» критерий дня — для конкретных reason-кодов в _alerts (вместо
    # общего low_readiness). Без baseline_resting_hr: HR — отдельный модификатор,
    # 5 взвешенных критериев от него не зависят.
    weakest_by_athlete: dict[uuid.UUID, str] = {
        entry.athlete_id: calc.readiness_breakdown(
            calc.ReadinessInput(
                mood=entry.mood,
                energy=entry.energy,
                sleep_quality=entry.sleep_quality,
                stress=entry.stress,
                soreness=entry.soreness,
                injury=entry.injury,
                symptom=entry.symptom,
            )
        )
        .components[0]
        .key
        for entry in entries
    }
    wellness = WellnessReportOut(
        filled=len(entries),
        total=total,
        avg_sleep_quality=calc.mean([float(e.sleep_quality) for e in entries]),
        avg_energy=calc.mean([float(e.energy) for e in entries]),
        avg_mood=calc.mean([float(e.mood) for e in entries]),
        avg_stress=calc.mean([float(e.stress) for e in entries]),
        avg_soreness=calc.mean([float(e.soreness) for e in entries]),
        avg_sleep_hours=calc.mean([float(e.sleep_hours) for e in entries if e.sleep_hours is not None]),
        with_pain=sum(1 for e in entries if e.soreness >= PAIN_THRESHOLD),
        with_injury_flag=sum(1 for e in entries if e.injury),
        with_symptom_flag=sum(1 for e in entries if e.symptom),
        missing=[p.name for p in players if p.athlete_id not in filled_ids],
    )

    # --- События: прошедшие и предстоящие ---
    boundary = datetime.combine(day, time.max, tzinfo=UTC)
    past_rows = await db.execute(
        select(Event)
        .where(Event.team_id == team_id, Event.planned_start <= boundary)
        .order_by(Event.planned_start.desc())
        .limit(EVENTS_LIMIT)
    )
    past = list(past_rows.scalars())
    upcoming_rows = await db.execute(
        select(Event)
        .where(Event.team_id == team_id, Event.planned_start > boundary)
        .order_by(Event.planned_start)
        .limit(EVENTS_LIMIT)
    )
    upcoming = list(upcoming_rows.scalars())

    return TeamSummaryOut(
        team_id=team_id,
        team_name=team_name,
        date=day,
        squad_size=total,
        readiness=readiness_gauge,
        load=load_gauge,
        performance=performance_gauge,
        availability=availability_gauge,
        wellness=wellness,
        past_events=await _event_stats(db, past, athlete_ids),
        upcoming_events=await _event_stats(db, upcoming, athlete_ids),
        alerts=_alerts(players, weakest_by_athlete),
    )


async def team_injuries(db: AsyncSession, team_id: uuid.UUID, day: date) -> TeamInjuriesOut:
    """Травмы (InjuryRecord) + болезни (флаг symptom в опросе) одним списком."""
    athletes = await _team_athletes(db, team_id)
    names = {uid: name for uid, name, _ in athletes}
    athlete_ids = list(names)
    if not athlete_ids:
        return TeamInjuriesOut(
            team_id=team_id, date=day, window_days=INJURY_WINDOW_DAYS, active=[], recent=[], hotspots=[]
        )

    window_start = day - timedelta(days=INJURY_WINDOW_DAYS - 1)
    availability = await _current_availability(db, athlete_ids, day)

    injury_rows = await db.execute(
        select(InjuryRecord)
        .where(InjuryRecord.athlete_id.in_(athlete_ids), InjuryRecord.start_date >= window_start)
        .order_by(InjuryRecord.start_date.desc())
    )
    active: list[TeamInjuryOut] = []
    recent: list[TeamInjuryOut] = []
    for record in injury_rows.scalars():
        end = record.end_date or day
        item = TeamInjuryOut(
            kind="injury",
            id=record.id,
            athlete_id=record.athlete_id,
            athlete_name=names.get(record.athlete_id, ""),
            title=record.type,
            body_region=record.body_region,
            body_side=record.body_side,
            injury_type=record.injury_type,
            symptom_type=None,
            severity=record.severity,
            status=record.status,
            start_date=record.start_date,
            end_date=record.end_date,
            days_out=max(0, (end - record.start_date).days),
            availability=availability.get(record.athlete_id),
        )
        (active if record.status == InjuryStatus.active else recent).append(item)

    # Болезни: последняя запись опроса с symptom=True за окно, по игроку
    symptom_rows = await db.execute(
        select(WellnessEntry)
        .where(
            WellnessEntry.athlete_id.in_(athlete_ids),
            WellnessEntry.symptom.is_(True),
            WellnessEntry.date >= window_start,
            WellnessEntry.date <= day,
        )
        .order_by(WellnessEntry.athlete_id, WellnessEntry.date.desc())
    )
    seen: set[uuid.UUID] = set()
    for entry in symptom_rows.scalars():
        if entry.athlete_id in seen:
            continue
        seen.add(entry.athlete_id)
        item = TeamInjuryOut(
            kind="illness",
            id=entry.id,
            athlete_id=entry.athlete_id,
            athlete_name=names.get(entry.athlete_id, ""),
            title=entry.symptom_details or "",
            body_region=None,
            body_side=None,
            injury_type=None,
            symptom_type=entry.symptom_type,
            severity=None,
            status=None,
            start_date=entry.date,
            end_date=None,
            days_out=(day - entry.date).days,
            availability=availability.get(entry.athlete_id),
        )
        # Симптом свежий (сегодня/вчера) — считаем действующим
        (active if (day - entry.date).days <= 1 else recent).append(item)

    active.sort(key=lambda i: i.start_date, reverse=True)
    recent.sort(key=lambda i: i.start_date, reverse=True)

    hotspot_counter = Counter(item.body_region for item in [*active, *recent] if item.body_region is not None)
    hotspots = [
        InjuryHotspotOut(body_region=region, count=count) for region, count in hotspot_counter.most_common()
    ]

    return TeamInjuriesOut(
        team_id=team_id,
        date=day,
        window_days=INJURY_WINDOW_DAYS,
        active=active,
        recent=recent,
        hotspots=hotspots,
    )


async def save_daily_comment(
    db: AsyncSession, team_id: uuid.UUID, athlete_id: uuid.UUID, day: date, viewer: User, text: str
) -> None:
    if day > await local_today(db, team_id):
        raise HTTPException(422, "Нельзя комментировать будущие дни")
    key = dict(team_id=team_id, date=day, athlete_id=athlete_id, author_id=viewer.id)
    text = text.strip()
    if text:
        stmt = insert(DailyComment).values(**key, text=text)
        await db.execute(stmt.on_conflict_do_update(index_elements=list(key), set_={"text": text}))
    else:
        await db.execute(delete(DailyComment).filter_by(**key))
    audit_service.log(
        db,
        viewer.id,
        "daily_comment.save" if text else "daily_comment.delete",
        "athlete",
        athlete_id,
        {"team_id": str(team_id), "day": day.isoformat()},
    )
    await db.commit()


async def _daily_comments(
    db: AsyncSession, team_id: uuid.UUID, day: date, viewer: User, athlete_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[DailyCommentOut]]:
    # Пустой список разрешает создание, отсутствие ключа скрывает поле ввода.
    author = aliased(User)
    rows = await db.execute(
        select(
            User.id,
            DailyComment.text,
            author.id,
            author.last_name,
            author.first_name,
            TeamMembership.team_role,
        )
        .outerjoin(
            DailyComment,
            and_(
                DailyComment.athlete_id == User.id, DailyComment.team_id == team_id, DailyComment.date == day
            ),
        )
        .outerjoin(author, author.id == DailyComment.author_id)
        .outerjoin(
            TeamMembership,
            and_(
                TeamMembership.user_id == author.id,
                TeamMembership.team_id == DailyComment.team_id,
                TeamMembership.team_role.in_(STAFF_ROLES),
            ),
        )
        .where(User.id.in_(athlete_ids), authz.active_team_staff_scope(viewer.id, User.id, team_id))
        .order_by(author.last_name, author.first_name, author.id)
    )
    result: dict[uuid.UUID, list[DailyCommentOut]] = {}
    for athlete_id, text, author_id, last, first, role in rows:
        comments = result.setdefault(athlete_id, [])
        if text:
            comments.append(
                DailyCommentOut(
                    author=" ".join(part for part in (first, last) if part),
                    author_role=role,
                    mine=author_id == viewer.id,
                    text=text,
                )
            )
    return result
