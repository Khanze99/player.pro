from datetime import date, datetime, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import TeamRole


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID


class Interval(BaseModel):
    start: time
    end: time

    @model_validator(mode="after")
    def minutes(self):
        for value in (self.start, self.end):
            if value.tzinfo or value.second or value.microsecond:
                raise ValueError("local_minutes_required")
        if self.end <= self.start:
            raise ValueError("invalid_interval")
        return self


class Publish(Command):
    date: date
    location: str = Field(min_length=1, max_length=160)
    team_ids: set[UUID] = Field(min_length=1, max_length=100)
    intervals: list[Interval] = Field(min_length=1, max_length=144)


class Book(Command):
    expected_version: int = Field(ge=1)


class Target(BaseModel):
    id: UUID
    version: int = Field(ge=1)


class Close(Command):
    slots: list[Target] = Field(min_length=1, max_length=1440)


class Changes(BaseModel):
    ids: list[UUID]
    skipped: list[UUID] = []


class Specialist(BaseModel):
    id: UUID
    name: str
    avatar_url: str | None
    roles: list[TeamRole]


class Candidate(Specialist):
    next_at: datetime


class Directory(BaseModel):
    timezone: str
    items: list[Candidate]
    next_cursor: int | None


class Slot(Target):
    starts_at: datetime
    ends_at: datetime
    location: str


class FreeSlot(Slot):
    event_conflict: bool


class Options(BaseModel):
    timezone: str
    items: list[FreeSlot]
    next_date: date | None


class Visit(Slot):
    booking_id: UUID
    specialist: Specialist
    cancelled: bool
    can_cancel: bool


class Mine(BaseModel):
    timezone: str
    items: list[Visit]
    next_visit: Visit | None


class Cancellation(BaseModel):
    booking_id: UUID
    closed: bool


class TeamOption(BaseModel):
    id: UUID
    name: str


class OwnerSlot(Slot):
    team_ids: list[UUID]
    booking_id: UUID | None
    athlete_name: str | None
    editable: bool


class Day(BaseModel):
    timezone: str
    teams: list[TeamOption]
    items: list[OwnerSlot]


class Counts(BaseModel):
    available: int = 0
    booked: int = 0


class Month(BaseModel):
    timezone: str
    today: date
    month: str
    days: dict[date, Counts]
