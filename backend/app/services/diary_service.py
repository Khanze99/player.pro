"""Недельный отчёт для штаба и администратора. Только фактические подходы и состав приёмов пищи."""

import math
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.enums import EventType
from app.models.event import Event
from app.models.exercise import Exercise
from app.models.nutrition import FoodLogEntry
from app.models.rpe import RpeEntry
from app.models.team import TeamMembership
from app.models.workout import WorkoutSession, WorkoutSessionSet
from app.schemas.diary import AthleteDiary, CompletedSet, IndividualTraining, MealRecord


async def week(db: AsyncSession, membership: TeamMembership, end: date) -> AthleteDiary:
    athlete = membership.user_id
    joined = membership.created_at.astimezone(ZoneInfo(settings.default_timezone)).date()
    report = AthleteDiary()
    if joined > end:
        return report
    start = max(joined, end - timedelta(days=6))
    if settings.feature_nutrition_enabled:
        food = FoodLogEntry
        rows = await db.execute(
            select(
                food.date.label("day"),
                food.meal,
                food.name,
                food.grams,
                food.kcal,
                food.protein,
                food.fat,
                food.carbs,
            )
            .where(
                food.athlete_id == athlete,
                food.date.between(start, end),
                food.created_at >= membership.created_at,
            )
            .order_by(food.date.desc(), food.created_at, food.id)
        )
        report.meals = [MealRecord(**row) for row in rows.mappings()]

    if not settings.feature_workouts_enabled:
        return report

    session = WorkoutSession
    rpe = RpeEntry
    # В календаре бывают и индивидуальные тренировки без конструктора.
    # RPE подтверждает выполнение, само по себе наличие плана — нет.
    rows = await db.execute(
        select(Event.id, Event.title, session, rpe)
        .outerjoin(
            session,
            and_(
                session.event_id == Event.id,
                session.athlete_id == athlete,
            ),
        )
        .outerjoin(
            rpe,
            and_(
                rpe.event_id == Event.id, rpe.athlete_id == athlete, rpe.created_at >= membership.created_at
            ),
        )
        .where(
            Event.created_by == athlete,
            Event.team_id.is_(None),
            Event.type == EventType.individual,
            (
                session.date.between(start, end)
                & session.finished_at.is_not(None)
                & (session.started_at >= membership.created_at)
            )
            | (session.id.is_(None) & rpe.date.between(start, end)),
        )
        .order_by(Event.planned_start.desc(), Event.id)
    )
    by_session = {}
    for event_id, title, workout, rating in rows:
        training = IndividualTraining(
            event_id=event_id,
            day=workout.date if workout else rating.date,
            name=workout.workout_name if workout else title,
            minutes=rating.duration_min
            if rating
            else max(1, math.ceil((workout.finished_at - workout.started_at).total_seconds() / 60)),
            exertion=rating.exertion if rating else None,
        )
        report.workouts.append(training)
        if workout:
            by_session[workout.id] = training
    if by_session:
        step = WorkoutSessionSet
        sets = await db.execute(
            select(
                step, Exercise.name_ru, Exercise.name_en, Exercise.name_es, Exercise.image_path.is_not(None)
            )
            .join(Exercise, Exercise.id == step.exercise_id)
            .where(step.session_id.in_(by_session), step.done.is_(True))
            .order_by(step.session_id, step.position, step.set_index)
        )
        for item, ru, en, es, has_image in sets:
            by_session[item.session_id].sets.append(
                CompletedSet(
                    exercise_id=item.exercise_id,
                    has_image=has_image,
                    position=item.position,
                    set_index=item.set_index,
                    name_ru=ru,
                    name_en=en,
                    name_es=es,
                    reps=item.reps,
                    weight_kg=item.weight_kg,
                    duration_sec=item.duration_sec,
                )
            )
    report.workouts.sort(key=lambda training: training.day, reverse=True)
    return report
