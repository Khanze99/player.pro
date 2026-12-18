"""Reset demo fixtures against real PostgreSQL, including post-migration dependencies."""

import uuid
from datetime import date

from sqlalchemy import func, select

from app.database import Base
from app.models.availability import AvailabilityBaseline, AvailabilityChange, AvailabilityRecord
from app.models.organization import Organization
from app.models.recovery_method import RecoveryMethodLog
from app.models.season_stats import SeasonPlayerStats
from app.models.user import User
from app.models.weight_goal import WeightGoal
from app.models.wellness import WellnessEntry
from app.models.workout import Workout, WorkoutSession
from scripts import seed_demo, seed_review_org


async def add_legacy_availability(db, organization, athlete, actor):
    record = AvailabilityRecord(athlete_id=athlete.id, set_by=actor.id, date=date.today(), status="modified")
    db.add(record)
    await db.flush()
    change = AvailabilityChange(
        athlete_id=athlete.id,
        org_id=organization.id,
        actor_id=actor.id,
        actor_role="head_coach",
        direction="coaching",
        date=date.today(),
        status="modified",
        source="legacy",
        version=1,
        request_id=uuid.uuid4(),
        legacy_record_id=record.id,
    )
    db.add_all(
        [
            change,
            AvailabilityBaseline(athlete_id=athlete.id, org_id=organization.id, start_date=date.today()),
        ]
    )
    await db.flush()
    return record.id, change.id


async def test_reset_removes_legacy_availability_before_records_and_preserves_other_users(db):
    org = Organization(name="Synthetic reset fixtures")
    other_org = Organization(name="Unrelated fixtures")
    db.add_all([org, other_org])
    await db.flush()
    demo = User(email=f"athlete@{seed_demo.DEMO_DOMAIN}", org_id=org.id)
    actor = User(email="staff@example.com", org_id=org.id)
    other = User(email="other@example.com", org_id=other_org.id)
    db.add_all([demo, actor, other])
    await db.flush()
    demo_id, actor_id, other_id = demo.id, actor.id, other.id
    await add_legacy_availability(db, org, demo, actor)
    kept_record, kept_change = await add_legacy_availability(db, other_org, other, other)
    await db.commit()

    assert await seed_demo.wipe_demo(db) == 1
    db.expunge_all()
    assert await db.get(User, demo_id) is None
    assert await db.get(AvailabilityBaseline, demo_id) is None
    assert await db.scalar(select(func.count()).select_from(AvailabilityRecord)) == 1
    assert await db.scalar(select(func.count()).select_from(AvailabilityChange)) == 1
    assert await db.get(User, actor_id) is not None
    assert await db.get(User, other_id) is not None
    assert await db.get(AvailabilityRecord, kept_record) is not None
    assert await db.get(AvailabilityChange, kept_change) is not None
    assert await seed_demo.wipe_demo(db) == 0


def test_reset_covers_every_non_cascading_user_foreign_key():
    handled = {f"{model.__tablename__}.{column}" for model, column in seed_demo.DEMO_OWNED}
    handled.add("events.created_by")  # demo-authored events are removed before their authors
    required = {
        f"{table.name}.{fk.parent.name}"
        for table in Base.metadata.tables.values()
        for fk in table.foreign_keys
        if fk.target_fullname == "users.id" and fk.ondelete not in {"CASCADE", "SET NULL"}
    }
    assert required <= handled, f"Uncovered reset dependencies: {sorted(required - handled)}"


async def test_review_refresh_handles_new_dependents_and_can_be_repeated(db):
    await seed_review_org.main_async("PlayerPro Demo", "Демо-команда", 2, False)
    athlete = await db.scalar(
        select(User).where(User.email.like(f"%@{seed_demo.DEMO_DOMAIN}"), User.global_role == "player")
    )
    athlete_id = athlete.id
    review = await db.scalar(select(User).where(User.email == seed_review_org.REVIEW_PLAYER))
    review_id = review.id
    entry = await db.scalar(select(WellnessEntry).where(WellnessEntry.athlete_id == athlete_id))
    record = await db.scalar(select(AvailabilityRecord).where(AvailabilityRecord.athlete_id == athlete_id))
    assert record is not None
    db.add_all(
        [
            AvailabilityChange(
                athlete_id=athlete_id,
                org_id=athlete.org_id,
                actor_id=record.set_by,
                actor_role="head_coach",
                direction="coaching",
                date=record.date,
                status=record.status,
                source="legacy",
                version=1,
                request_id=uuid.uuid4(),
                legacy_record_id=record.id,
            ),
            AvailabilityBaseline(athlete_id=athlete_id, org_id=athlete.org_id, start_date=record.date),
            RecoveryMethodLog(entry_id=entry.id, method="massage"),
            WeightGoal(user_id=athlete_id, start_weight_kg=80, target_weight_kg=78),
            SeasonPlayerStats(
                athlete_id=athlete_id,
                created_by=record.set_by,
                sport="football",
                season="2026/27",
                team_label="Демо-команда",
            ),
            WorkoutSession(athlete_id=athlete_id, workout_name="Synthetic session", date=date.today()),
            Workout(owner_id=athlete_id, name="Synthetic template"),
        ]
    )
    await db.commit()

    await seed_review_org.main_async("PlayerPro Demo", "Демо-команда", 2, True)
    db.expunge_all()
    assert await db.get(User, athlete_id) is None
    assert await db.get(User, review_id) is not None
    assert await db.scalar(select(func.count()).select_from(User)) == len(seed_demo.ROSTER) + 4
    assert await db.scalar(select(func.count()).select_from(WellnessEntry)) > 0
    assert await db.scalar(select(func.count()).select_from(RecoveryMethodLog)) == 0
    await db.rollback()
    await seed_review_org.main_async("PlayerPro Demo", "Демо-команда", 2, True)
