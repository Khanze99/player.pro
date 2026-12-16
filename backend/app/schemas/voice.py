from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.models.enums import BodySide, RecoveryMethod
from app.schemas.wellness import PainPointIn

VoiceLanguage = Literal["ru", "en", "es"]
VoiceForm = Literal["wellness", "rpe"]
Score = Annotated[int, Field(strict=True, ge=1, le=10)]
# Only zones drawn in mobile/src/components/mannequinPaths.ts.
CENTER = ("head", "chest", "upper_back", "lower_back")
PAIRED = (
    "shoulder",
    "elbow",
    "forearm",
    "hand",
    "quad",
    "knee",
    "shin",
    "ankle",
    "foot",
    "glute",
    "hamstring",
    "calf",
)


class Point(PainPointIn):
    model_config = ConfigDict(extra="forbid")
    side: BodySide = Field(...)
    severity: Score


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    needs_review: bool = Field(default=False, strict=True)


class WellnessDraft(Draft):
    sleep_quality: Score | None = None
    sleep_hours: float | None = Field(default=None, ge=3, le=12, strict=True)
    mood: Score | None = None
    energy: Score | None = None
    stress: Score | None = None
    soreness: Score | None = None
    resting_hr: int | None = Field(default=None, ge=20, le=250, strict=True)
    comment: str | None = Field(default=None, max_length=1000)
    pain_points: list[Point] = Field(default_factory=list, max_length=40)
    recovery_methods: list[RecoveryMethod] = Field(default_factory=list, max_length=4)

    @model_validator(mode="before")
    @classmethod
    def skip_incomplete_points(cls, data: object) -> object:
        if not isinstance(data, dict) or not isinstance(data.get("pain_points"), list):
            return data
        valid = []
        for item in data["pain_points"]:
            try:
                valid.append(Point.model_validate(item))
            except ValidationError:
                continue
        if len(valid) != len(data["pain_points"]):
            return {**data, "pain_points": valid, "needs_review": True}
        return data

    @model_validator(mode="after")
    def visible_points(self) -> "WellnessDraft":
        unique = {}
        for p in self.pain_points:
            allowed = CENTER if p.side == BodySide.center else PAIRED
            key = p.region, p.side
            if p.region not in allowed or key in unique:
                self.needs_review = True
                continue
            unique[key] = p
        self.pain_points = list(unique.values())
        self.recovery_methods = list(dict.fromkeys(self.recovery_methods))
        return self


class RpeDraft(Draft):
    exertion: Score | None = None
    performance: Score | None = None
    duration_min: int | None = Field(default=None, strict=True, ge=5, le=300)


class VoiceResult(BaseModel):
    performance_suggestion: Score | None = None
    transcript: str
    draft: WellnessDraft | RpeDraft
