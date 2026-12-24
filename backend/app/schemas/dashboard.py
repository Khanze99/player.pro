import uuid
from datetime import date as date_type
from datetime import datetime

from pydantic import BaseModel, Field

from app.core.availability import Direction
from app.models.enums import (
    AvailabilityStatus,
    BodyRegion,
    BodySide,
    EventType,
    InjurySeverity,
    InjuryStatus,
    InjuryType,
    SymptomType,
    TeamRole,
)


class SquadRestrictionOut(BaseModel):
    direction: Direction
    status: AvailabilityStatus
    comment: str | None


class DailyCommentIn(BaseModel):
    model_config = {"extra": "forbid"}
    text: str = Field(max_length=500, pattern=r"^[^\x00]*$")


class DailyCommentOut(BaseModel):
    author: str
    author_role: TeamRole | None
    mine: bool
    text: str


class SquadPlayerOut(BaseModel):
    """Строка экрана Squad Status (раздел 3.2 ТЗ)."""

    athlete_id: uuid.UUID
    daily_comments: list[DailyCommentOut] | None = None
    avatar_url: str | None = None
    name: str
    position: str | None
    is_birthday: bool = False
    readiness: int | None
    readiness_zone: str | None
    acwr: float | None
    load_zone: str
    daily_load: float
    load_7d: float
    performance_7d: float | None
    availability: AvailabilityStatus | None
    icd10_code: str | None = None
    restrictions: list[SquadRestrictionOut] = Field(default_factory=list)
    availability_percent: float | None
    wellness_filled: bool
    active_injury: bool
    hr_flag: bool
    #: Отметил сегодня хоть одну точку на карте боли (wellness.pain_points),
    #: необязательно оформлено как InjuryRecord (active_injury): просто «гляньте».
    has_pain_points: bool
    #: Сегодня менструация — только если дано согласие уровня coach, иначе всегда
    #: False (как и у остальных спецкатегорий: нет согласия выглядит так же, как
    #: нет данных, см. docs/plan-women-health-nutrition.md). Детали — в отчёте игрока.
    on_period: bool


class SquadStatusOut(BaseModel):
    team_id: uuid.UUID
    date: date_type
    today: date_type  # Верхняя граница календаря в часовом поясе организации.
    is_today: bool = True
    can_upload_avatars: bool = False
    players: list[SquadPlayerOut]


# ---------------------------------------------------------------- Summary


class MetricGaugeOut(BaseModel):
    """Бублик: значение, шкала, зона-цвет и распределение состава по зонам."""

    value: float | None  # None — данных нет
    scale_max: float  # верх шкалы для отрисовки дуги
    zone: str  # green | yellow | red | no_data
    covered: int  # по скольким игрокам посчитано
    total: int
    distribution: dict[str, int]  # зона → сколько игроков


class WellnessReportOut(BaseModel):
    """Утренний отчёт по опросам за день."""

    filled: int
    total: int
    avg_sleep_quality: float | None
    avg_energy: float | None
    avg_mood: float | None
    avg_stress: float | None
    avg_soreness: float | None
    avg_sleep_hours: float | None
    with_pain: int  # soreness >= 7
    with_injury_flag: int
    with_symptom_flag: int
    missing: list[str]  # имена не заполнивших


class DashboardEventOut(BaseModel):
    id: uuid.UUID
    type: EventType
    title: str | None
    planned_start: datetime
    planned_duration_min: int
    present: int
    absent: int
    rpe_filled: int
    avg_exertion: float | None
    avg_load: float | None


class TeamAlertOut(BaseModel):
    """Строка командного отчёта: игрок и что с ним не так."""

    athlete_id: uuid.UUID
    name: str
    severity: str  # risk | caution
    reasons: list[str]  # машиночитаемые коды, текст подставляет клиент


class TeamSummaryOut(BaseModel):
    team_id: uuid.UUID
    team_name: str
    date: date_type
    squad_size: int
    readiness: MetricGaugeOut
    load: MetricGaugeOut
    performance: MetricGaugeOut
    availability: MetricGaugeOut
    wellness: WellnessReportOut
    past_events: list[DashboardEventOut]
    upcoming_events: list[DashboardEventOut]
    alerts: list[TeamAlertOut]


# ---------------------------------------------------------------- Injuries


class TeamInjuryOut(BaseModel):
    """Запись раздела «Травмы и болезни». kind разводит источник данных."""

    kind: str  # injury | illness
    id: uuid.UUID
    athlete_id: uuid.UUID
    athlete_name: str
    title: str
    body_region: BodyRegion | None
    body_side: BodySide | None
    injury_type: InjuryType | None
    symptom_type: SymptomType | None
    severity: InjurySeverity | None
    status: InjuryStatus | None
    start_date: date_type
    end_date: date_type | None
    days_out: int
    availability: AvailabilityStatus | None


class InjuryHotspotOut(BaseModel):
    """Что чаще всего болит — по зонам тела, за окно."""

    body_region: BodyRegion
    count: int


class TeamInjuriesOut(BaseModel):
    team_id: uuid.UUID
    date: date_type
    window_days: int
    active: list[TeamInjuryOut]
    recent: list[TeamInjuryOut]  # закрытые за окно
    hotspots: list[InjuryHotspotOut]
