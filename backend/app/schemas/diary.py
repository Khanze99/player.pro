import uuid
from datetime import date

from pydantic import BaseModel

from app.models.enums import MealType
from app.schemas.nutrition import MacroTotals


class MealRecord(MacroTotals):
    day: date
    meal: MealType
    name: str
    grams: float


class CompletedSet(BaseModel):
    position: int
    set_index: int
    exercise_id: uuid.UUID
    has_image: bool
    name_ru: str
    name_en: str
    name_es: str
    reps: int | None
    weight_kg: float | None
    duration_sec: int | None


class IndividualTraining(BaseModel):
    day: date
    event_id: uuid.UUID
    name: str | None
    minutes: int
    exertion: int | None
    sets: list[CompletedSet] = []


class AthleteDiary(BaseModel):
    workouts: list[IndividualTraining] = []
    meals: list[MealRecord] = []
