"""Локальные клубные фикстуры не затрагивают другие организации и ввод пользователя."""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.config import Settings
from app.models.availability import AvailabilityBaseline, AvailabilityChange
from app.models.branding import OrganizationBranding
from app.models.enums import TeamRole
from app.models.organization import Organization
from app.models.policy_consent import PolicyConsent
from app.models.rpe import RpeEntry
from app.models.user import User
from app.models.wellness import WellnessEntry
from app.schemas.branding import ThemeTokens
from scripts import seed_akbars_demo as seed
from scripts.seed_branding import warnings_for


@pytest.mark.parametrize(
    "url,debug",
    [
        ("postgresql+asyncpg://user:password@production.example/playerpro", True),
        ("postgresql+asyncpg://user:password@localhost/playerpro_test", True),
        ("postgresql+asyncpg://user:password@localhost/playerpro", False),
    ],
)
def test_seed_refuses_non_local_demo_database(url, debug):
    with pytest.raises(SystemExit, match="локальная БД"):
        seed.require_local_database(Settings(database_url=url, debug=debug))


def test_theme_does_not_confuse_brand_with_status_colors():
    raw = json.loads((seed.ROOT / "themes/akbars.json").read_text())
    raw.pop("_comment")
    assert warnings_for(ThemeTokens(**raw)) == []


async def test_review_email_cannot_take_over_existing_account(db):
    org = Organization(name="Другая организация")
    db.add(org)
    await db.flush()
    user = User(email=seed.COACH, org_id=org.id)
    db.add(user)
    await db.commit()
    with pytest.raises(SystemExit, match="занят"):
        await seed.ensure_user(db, seed.COACH, TeamRole.head_coach)
    await db.refresh(user)
    assert user.org_id == org.id


async def counts(db):
    return [
        await db.scalar(select(func.count()).select_from(model))
        for model in (
            User,
            WellnessEntry,
            RpeEntry,
            PolicyConsent,
            AvailabilityBaseline,
            AvailabilityChange,
        )
    ]


async def test_seed_repeat_preserves_responses_consents_and_restrictions(db):
    other = Organization(name="Существующий клуб")
    db.add(other)
    await db.commit()
    await seed.seed_database(db)
    before = await counts(db)
    branding = await db.get(OrganizationBranding, seed.ORG_ID)
    version = branding.version
    coach = await db.get(User, seed.demo_id(seed.COACH))
    restricted = await db.get(AvailabilityBaseline, seed.demo_id(seed.ROSTER[3][1]))
    state_before = await seed.availability_service.get_state(db, coach, restricted.athlete_id)
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    entry = await db.scalar(
        select(WellnessEntry).where(
            WellnessEntry.athlete_id == seed.demo_id(seed.ROSTER[1][1]),
            WellnessEntry.date == today,
        )
    )
    entry.sleep_quality = 2
    revoked = await db.scalar(select(PolicyConsent).where(PolicyConsent.user_id == seed.demo_id(seed.PLAYER)))
    revoked.revoked_at = datetime.now(ZoneInfo("UTC"))
    await db.commit()

    await seed.seed_database(db)

    assert await counts(db) == before
    await db.refresh(entry)
    await db.refresh(revoked)
    await db.refresh(branding)
    assert entry.sleep_quality == 2
    assert revoked.revoked_at is not None
    assert branding.version == version
    state_after = await seed.availability_service.get_state(db, coach, restricted.athlete_id)
    assert state_after.model_dump() == state_before.model_dump()
    assert (await db.get(Organization, other.id)).name == "Существующий клуб"


async def test_review_player_today_is_available_for_manual_submission(db):
    await seed.seed_database(db)
    player = await db.get(User, seed.demo_id(seed.PLAYER))
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    for model in (WellnessEntry, RpeEntry):
        assert (
            await db.scalar(
                select(func.count())
                .select_from(model)
                .where(
                    model.athlete_id == player.id,
                    model.date == today,
                )
            )
            == 0
        )
    assert (
        await db.scalar(
            select(func.count())
            .select_from(WellnessEntry)
            .where(
                WellnessEntry.athlete_id == player.id,
                WellnessEntry.date < today,
            )
        )
        > 0
    )
    assert await seed.availability_service.current_status(db, player.id, today) == "full"
