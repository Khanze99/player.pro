"""Изолированное локальное демо ХК «Ак Барс», без изменения рубиновских аккаунтов.

make seed-akbars — предварительная проверка; make seed-akbars apply=1 — заполнение.
Только localhost/playerpro с DEBUG=true. Повторный запуск добавляет пропуски,
но не перезаписывает ответы, согласия и ограничения уже созданных пользователей.
"""

import argparse
import asyncio
import json
import random
import sys
import uuid
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.config import Settings, settings  # noqa: E402
from app.database import AsyncSessionLocal  # noqa: E402
from app.models.availability import AvailabilityBaseline  # noqa: E402
from app.models.branding import OrganizationBranding  # noqa: E402
from app.models.enums import (  # noqa: E402
    AttendanceStatus,
    AvailabilityStatus,
    EventType,
    GlobalRole,
    PolicyConsentKind,
    Sex,
    TeamRole,
    UserStatus,
)
from app.models.event import Attendance, Event  # noqa: E402
from app.models.organization import Organization  # noqa: E402
from app.models.policy_consent import PolicyConsent  # noqa: E402
from app.models.rpe import RpeEntry  # noqa: E402
from app.models.team import Team, TeamMembership  # noqa: E402
from app.models.user import AthleteProfile, User  # noqa: E402
from app.models.wellness import WellnessEntry  # noqa: E402
from app.schemas.availability import AvailabilityChangeIn  # noqa: E402
from app.schemas.branding import ThemeTokens  # noqa: E402
from app.services import analytics_service, availability_service, branding_service  # noqa: E402
from scripts import seed_demo as demo  # noqa: E402
from scripts.seed_branding import place_logo, warnings_for  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ORG_NAME = "ХК Ак Барс"
TEAM_NAME = "Ак Барс · демо"
DOMAIN = "demo.akbars.playerpro.local"
COACH = "review-akbars-coach@player-pro.ru"
MEDIC = "review-akbars-medic@player-pro.ru"
PLAYER = "review-akbars-player@player-pro.ru"
DAYS = 35


def demo_id(key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"playerpro:local-demo:akbars:{key}")


ORG_ID = demo_id("organization")
TEAM_ID = demo_id("team")
POSITIONS = ["вратарь"] * 3 + ["защитник"] * 8 + ["центральный нападающий"] * 5 + ["крайний нападающий"] * 9
ROSTER = [("Тимур Сафин", PLAYER)] + [
    (name, f"player-{index:02}@{DOMAIN}") for index, (name, _) in enumerate(demo.ROSTER[:24], 1)
]


def require_local_database(config: Settings) -> None:
    url = make_url(config.database_url)
    if not config.debug or url.host not in {"localhost", "127.0.0.1", "::1"} or url.database != "playerpro":
        raise SystemExit("Разрешена только локальная БД playerpro с DEBUG=true")


async def ensure_organization(db: AsyncSession) -> tuple[Organization, Team]:
    namesakes = await db.scalars(select(Organization).where(Organization.name == ORG_NAME))
    if any(org.id != ORG_ID for org in namesakes):
        raise SystemExit("Организация с таким названием уже есть вне локального демо; остановлено")
    org = await db.get(Organization, ORG_ID)
    if org is None:
        org = Organization(id=ORG_ID, name=ORG_NAME, timezone="Europe/Moscow", locale="ru")
        db.add(org)
        await db.flush()
    team = await db.get(Team, TEAM_ID)
    if team is None:
        team = Team(id=TEAM_ID, org_id=org.id, name=TEAM_NAME, short_name="Ак Барс", sport="hockey")
        db.add(team)
        await db.flush()
    if team.org_id != ORG_ID or team.sport != "hockey":
        raise SystemExit("Демо-команда уже изменена; не перезаписываю её")
    return org, team


async def add_demo_consents(db: AsyncSession, user: User) -> None:
    # Это только фикстуры новых вымышленных аккаунтов, не согласия реальных людей.
    for kind, version in (
        (PolicyConsentKind.terms, settings.terms_policy_version),
        (PolicyConsentKind.health_data, settings.health_consent_policy_version),
    ):
        db.add(PolicyConsent(user_id=user.id, kind=kind, policy_version=version))


async def ensure_user(db: AsyncSession, email: str, role: TeamRole) -> tuple[User, bool]:
    user = await db.scalar(select(User).where(User.email == email))
    if user is not None:
        if user.id != demo_id(email) or user.org_id != ORG_ID:
            raise SystemExit("Адрес демо-аккаунта уже занят другим пользователем; остановлено")
        return user, False
    user = User(
        id=demo_id(email),
        org_id=ORG_ID,
        email=email,
        status=UserStatus.active,
        global_role=GlobalRole.player if role == TeamRole.athlete else GlobalRole.staff,
        email_verified=True,
        locale="ru",
        first_name="Демо",
        last_name="Врач" if role == TeamRole.medic else "Тренер",
    )
    db.add(user)
    await db.flush()
    db.add(TeamMembership(user_id=user.id, team_id=TEAM_ID, team_role=role))
    await add_demo_consents(db, user)
    return user, True


async def ensure_athlete(db: AsyncSession, index: int, today: date) -> tuple[User, bool]:
    name, email = ROSTER[index]
    user, created = await ensure_user(db, email, TeamRole.athlete)
    if not created:
        return user, False
    user.first_name, user.last_name = name.split(" ", 1)
    db.add(
        AthleteProfile(
            user_id=user.id,
            sex=Sex.male,
            position=POSITIONS[index],
            baseline_resting_hr=52 + index % 8,
            birthdate=date(1998 + index % 7, index % 12 + 1, index % 27 + 1),
            height_cm=177 + index % 17,
            weight_kg=76 + index % 23,
        )
    )
    await availability_service.initialize_athlete(db, user)
    baseline = await db.get(AvailabilityBaseline, user.id)
    # Backfill относится только к только что созданному вымышленному игроку.
    baseline.start_date = today - timedelta(days=DAYS - 1)
    return user, True


async def ensure_events(db: AsyncSession, coach: User, today: date) -> list[Event]:
    events = []
    for offset in range(-DAYS + 1, 8):
        day = today + timedelta(days=offset)
        if day.weekday() == 3:
            continue
        event_id = demo_id(f"event:{day}")
        event = await db.get(Event, event_id)
        if event is None:
            match = day.weekday() in {2, 5}
            event = Event(
                id=event_id,
                team_id=TEAM_ID,
                created_by=coach.id,
                type=EventType.match if match else EventType.training,
                title="Ак Барс — Демо-соперник" if match else "Ледовая тренировка",
                planned_start=datetime.combine(day, time(18), tzinfo=ZoneInfo("Europe/Moscow")),
                planned_duration_min=90 if match else 75,
            )
            db.add(event)
        events.append(event)
    await db.flush()
    return events


def wellness_values(index: int, day: date) -> dict:
    rng = random.Random(f"akbars:{index}:{day}")
    archetype = demo.ARCHETYPES[index]
    band = demo.WELLNESS_BANDS[demo.wellness_band(archetype.wellness, rng)]
    values = {
        key: rng.randint(*band[key]) for key in ("mood", "energy", "sleep_quality", "stress", "soreness")
    }
    return dict(
        values, sleep_hours=round(rng.uniform(6, 9), 1), resting_hr=52 + index % 8 + rng.randint(-3, 5)
    )


async def ensure_wellness(db: AsyncSession, index: int, today: date) -> None:
    user_id = demo_id(ROSTER[index][1])
    existing = set(await db.scalars(select(WellnessEntry.date).where(WellnessEntry.athlete_id == user_id)))
    for offset in range(DAYS):
        day = today - timedelta(days=offset)
        if day in existing or (index == 0 and day == today):
            continue
        rng = random.Random(f"akbars:skip:{index}:{day}")
        if day != today and rng.random() < 0.08:
            continue
        db.add(WellnessEntry(athlete_id=user_id, date=day, **wellness_values(index, day)))


async def ensure_rpe(db: AsyncSession, index: int, events: list[Event]) -> None:
    user_id = demo_id(ROSTER[index][1])
    existing = set(await db.scalars(select(RpeEntry.event_id).where(RpeEntry.athlete_id == user_id)))
    now = datetime.now(UTC)
    today = now.astimezone(ZoneInfo("Europe/Moscow")).date()
    for event in events:
        day = event.planned_start.astimezone(ZoneInfo("Europe/Moscow")).date()
        if event.id in existing or event.planned_start + timedelta(minutes=event.planned_duration_min) > now:
            continue
        if index == 0 and day == today:
            continue
        rng = random.Random(f"akbars:rpe:{index}:{day}")
        multiplier = demo.load_multiplier(demo.ARCHETYPES[index].load, day, today)
        exertion = max(1, min(10, round((7 if event.type == EventType.match else 5) * multiplier)))
        duration = max(20, round(event.planned_duration_min * min(1.5, multiplier)))
        db.add(
            RpeEntry(
                athlete_id=user_id,
                event_id=event.id,
                date=day,
                exertion=exertion,
                performance=demo.performance_for(demo.ARCHETYPES[index].wellness, rng),
                duration_min=duration,
                session_load=exertion * duration,
            )
        )
        if await db.get(Attendance, (event.id, user_id)) is None:
            db.add(Attendance(event_id=event.id, user_id=user_id, status=AttendanceStatus.present))


async def seed_restriction(db: AsyncSession, athlete: User, actor: User) -> None:
    medical = actor.email == MEDIC
    baseline = await db.get(AvailabilityBaseline, athlete.id)
    await availability_service.save_change(
        db,
        actor,
        AvailabilityChangeIn(
            athlete_id=athlete.id,
            direction="medical" if medical else "coaching",
            date=await availability_service.local_today(db, athlete.id) - timedelta(days=3),
            status=AvailabilityStatus.unavailable if medical else AvailabilityStatus.modified,
            comment="Демо: восстановление, без участия в занятиях"
            if medical
            else "Демо: индивидуальная нагрузка",
            medical_note="Демонстрационная запись: восстановление после ушиба" if medical else None,
            expected_version=baseline.version,
            request_id=demo_id(f"initial-restriction:{athlete.id}"),
        ),
    )


async def apply_branding(db: AsyncSession) -> None:
    raw = json.loads((ROOT / "themes/akbars.json").read_text())
    raw.pop("_comment", None)
    tokens = ThemeTokens(**raw)
    problems = warnings_for(tokens)
    if problems:
        raise SystemExit(f"Палитра не прошла проверку: {problems}")
    logo = place_logo(ORG_ID, ROOT.parent / "images/akbars.png")
    current = await db.get(OrganizationBranding, ORG_ID)
    if current and current.tokens == tokens.model_dump(mode="json") and current.logo_url == logo:
        return
    await branding_service.set_branding(db, ORG_ID, tokens, logo)


async def seed_database(db: AsyncSession) -> None:
    await ensure_organization(db)
    coach, _ = await ensure_user(db, COACH, TeamRole.head_coach)
    medic, _ = await ensure_user(db, MEDIC, TeamRole.medic)
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    events = await ensure_events(db, coach, today)
    new_restrictions = []
    for index in range(len(ROSTER)):
        athlete, created = await ensure_athlete(db, index, today)
        await ensure_wellness(db, index, today)
        await ensure_rpe(db, index, events)
        if created and index in {3, 7, 12, 21, 22}:
            new_restrictions.append((athlete, medic if index in {21, 22} else coach))
    await db.commit()
    for athlete, actor in new_restrictions:
        await seed_restriction(db, athlete, actor)
    for _, email in ROSTER:
        await analytics_service.recalc_athlete(db, demo_id(email), end_date=today, commit=False)
    await db.commit()
    await apply_branding(db)


async def run(apply: bool) -> None:
    require_local_database(settings)
    print(f"Локальное демо: {ORG_NAME} / {TEAM_NAME}; 25 игроков; история {DAYS} дней")
    print(f"Аккаунты: {COACH}, {MEDIC}, {PLAYER}")
    if not apply:
        print("Без изменений. Для заполнения: make seed-akbars apply=1")
        return
    async with AsyncSessionLocal() as db:
        await seed_database(db)
    print("Готово. У ревью-игрока сегодняшний опрос и RPE оставлены для ручного заполнения.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="заполнить локальное демо")
    asyncio.run(run(parser.parse_args().apply))
