"""Демо-данные для дашборда: команда из 25 игроков + месяц нагрузки и опросов.

Запуск:  make seed            (по умолчанию 30 дней в «ФK РУБИН» / «Основа»)
         make seed-reset      (снести прошлый сид и насыпать заново)

Все созданные игроки имеют email вида <slug>@demo.playerpro.local — по этому
домену работает --reset, поэтому реальные пользователи никогда не затрагиваются.

Данные строятся по недельному микроциклу и архетипам нагрузки, чтобы на Squad
Status оказались представлены все зоны ACWR и все зоны Readiness одновременно.
"""

import argparse
import asyncio
import random
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete, select  # noqa: E402

from app.config import settings as app_settings  # noqa: E402
from app.database import AsyncSessionLocal  # noqa: E402
from app.models.appointments import Appointment, AppointmentRequest, AppointmentSlot  # noqa: E402
from app.models.audit import AuditLog  # noqa: E402
from app.models.availability import AvailabilityBaseline, AvailabilityChange, AvailabilityRecord  # noqa: E402
from app.models.consent import DataConsent  # noqa: E402
from app.models.cycle import CycleLog, CycleSettings  # noqa: E402
from app.models.daily_comment import DailyComment  # noqa: E402
from app.models.enums import (  # noqa: E402
    AttendanceStatus,
    AvailabilityStatus,
    BodyRegion,
    BodySide,
    ConsentAudience,
    ConsentScope,
    EventType,
    GlobalRole,
    InjurySeverity,
    InjuryStatus,
    InjuryType,
    Sex,
    SymptomType,
    TeamRole,
    UserStatus,
)
from app.models.event import Attendance, Event  # noqa: E402
from app.models.exercise import Exercise  # noqa: E402
from app.models.injury import InjuryRecord  # noqa: E402
from app.models.invitation import Invitation  # noqa: E402
from app.models.medical_exam import MedicalExam  # noqa: E402
from app.models.metric import DailyMetric, Streak  # noqa: E402
from app.models.notification import Notification  # noqa: E402
from app.models.nutrition import FoodItem, FoodLogEntry, NutritionTarget  # noqa: E402
from app.models.organization import Organization  # noqa: E402
from app.models.pain_point import PainPoint  # noqa: E402
from app.models.policy_consent import PolicyConsent  # noqa: E402
from app.models.recovery_method import RecoveryMethodLog  # noqa: E402
from app.models.rpe import RpeEntry  # noqa: E402
from app.models.season_stats import SeasonPlayerStats  # noqa: E402
from app.models.team import Team, TeamMembership  # noqa: E402
from app.models.user import AthleteProfile, RefreshToken, User  # noqa: E402
from app.models.weight_goal import WeightGoal  # noqa: E402
from app.models.wellness import WellnessEntry  # noqa: E402
from app.models.workout import Workout, WorkoutSession  # noqa: E402
from app.services import analytics_service  # noqa: E402

DEMO_DOMAIN = "demo.playerpro.local"

FUTURE_DAYS = 7  # события вперёд, чтобы на дашборде был блок «предстоящие»

ORG_NAME = "ФK РУБИН"
TEAM_NAME = "Основа"
COACH_EMAIL = f"coach@{DEMO_DOMAIN}"
# Нужен отдельный логин с team_role=medic: без него audience=medic в демо-команде
# просто некому посмотреть — такое согласие не покрывает coach/head_coach
# (см. seed_cycle_demo() и consent_service._AUDIENCE_RANK).
MEDIC_EMAIL = f"medic@{DEMO_DOMAIN}"

# 25 игроков: имя + амплуа. Амплуа кладём в AthleteProfile.position — это его место.
ROSTER: list[tuple[str, str]] = [
    ("Артём Соколов", "вратарь"),
    ("Дмитрий Волков", "вратарь"),
    ("Игорь Лебедев", "правый защитник"),
    ("Максим Орлов", "правый защитник"),
    ("Роман Кузнецов", "центральный защитник"),
    ("Никита Морозов", "центральный защитник"),
    ("Егор Павлов", "центральный защитник"),
    ("Сергей Новиков", "левый защитник"),
    ("Андрей Зайцев", "левый защитник"),
    ("Владислав Ершов", "опорный полузащитник"),
    ("Кирилл Медведев", "опорный полузащитник"),
    ("Илья Тарасов", "центральный полузащитник"),
    ("Данила Фомин", "центральный полузащитник"),
    ("Марк Беляев", "центральный полузащитник"),
    ("Тимур Гафуров", "атакующий полузащитник"),
    ("Руслан Исаев", "атакующий полузащитник"),
    ("Александр Шилов", "правый вингер"),
    ("Павел Громов", "правый вингер"),
    ("Денис Крылов", "левый вингер"),
    ("Матвей Савин", "левый вингер"),
    ("Глеб Логинов", "нападающий"),
    ("Юрий Панов", "нападающий"),
    ("Степан Рябов", "нападающий"),
    ("Алексей Дроздов", "нападающий"),
    ("Виктор Самойлов", "нападающий"),
]

# Женская часть состава — исключительно чтобы на дашборде/в отчёте было что
# смотреть по docs/plan-women-health-nutrition.md (цикл). FEMALE_NAMES ниже
# помечает их sex=female в AthleteProfile; цикл-данные сеются отдельно,
# seed_cycle_demo(), с разными состояниями доступа, чтобы сразу видно обе ветки:
# видно (есть согласие, coach или medic) / скрыто (согласия вообще нет).
ROSTER += [
    ("Алина Соколова", "центральный защитник"),
    ("Виктория Орлова", "атакующий полузащитник"),
    ("Екатерина Громова", "нападающий"),
    ("Марина Беляева", "левый вингер"),
]
FEMALE_NAMES: frozenset[str] = frozenset(name for name, _ in ROSTER[-4:])


@dataclass(frozen=True)
class Archetype:
    """Как игрок нагружается и как себя чувствует — задаёт итоговые зоны на дашборде."""

    load: str  # spike | overreaching | steady | detrained | returning
    wellness: str  # green | yellow | red | mixed
    injured: bool = False


# Раскладка на 25 человек: все зоны ACWR и Readiness представлены одновременно.
ARCHETYPES: list[Archetype] = [
    Archetype("spike", "red"),  # перегруз + плохое самочувствие — верх списка
    Archetype("spike", "yellow"),
    Archetype("spike", "mixed"),
    Archetype("overreaching", "red"),
    Archetype("overreaching", "yellow"),
    Archetype("overreaching", "yellow"),
    Archetype("overreaching", "green"),
    Archetype("steady", "green"),
    Archetype("steady", "green"),
    Archetype("steady", "green"),
    Archetype("steady", "green"),
    Archetype("steady", "mixed"),
    Archetype("steady", "mixed"),
    Archetype("steady", "yellow"),
    Archetype("steady", "yellow"),
    Archetype("steady", "green"),
    Archetype("steady", "green"),
    Archetype("steady", "mixed"),
    Archetype("detrained", "green"),
    Archetype("detrained", "yellow"),
    Archetype("detrained", "green"),
    Archetype("returning", "yellow", injured=True),  # активная травма
    Archetype("returning", "red", injured=True),
    Archetype("steady", "red"),
    Archetype("steady", "green"),
    # Женская часть состава (см. ROSTER/FEMALE_NAMES выше) — обычная нагрузка,
    # ничего специфичного в архетипе: цикл задаётся отдельно, seed_cycle_demo().
    Archetype("steady", "yellow"),
    Archetype("steady", "mixed"),
    Archetype("steady", "green"),
    Archetype("steady", "green"),
]

# Недельный микроцикл: Пн=0 … Вс=6. None — выходной (0 AU, но не пропуск).
MICROCYCLE: dict[int, tuple[EventType, int, str] | None] = {
    0: None,  # Пн — выходной
    1: (EventType.training, 90, "Тренировка"),
    2: (EventType.training, 105, "Тренировка +"),
    3: (EventType.training, 90, "Тренировка"),
    4: (EventType.training, 70, "Предыгровая"),
    5: (EventType.match, 95, "Матч"),
    6: (EventType.training, 45, "Восстановление"),
}

# Травмы: свободный заголовок + структурная зона (те же энумы, что у карты боли)
ACTIVE_INJURIES: list[tuple[str, BodyRegion, BodySide, InjuryType, InjurySeverity]] = [
    (
        "Надрыв задней поверхности бедра",
        BodyRegion.hamstring,
        BodySide.left,
        InjuryType.muscle,
        InjurySeverity.moderate,
    ),
    (
        "Растяжение приводящей мышцы",
        BodyRegion.groin,
        BodySide.right,
        InjuryType.muscle,
        InjurySeverity.minor,
    ),
    (
        "Повреждение связок голеностопа",
        BodyRegion.ankle,
        BodySide.right,
        InjuryType.ligament,
        InjurySeverity.moderate,
    ),
    (
        "Тендинит коленного сустава",
        BodyRegion.knee,
        BodySide.left,
        InjuryType.tendon,
        InjurySeverity.minor,
    ),
    (
        "Укус клеща, наблюдение врача",
        BodyRegion.calf,
        BodySide.right,
        InjuryType.other,
        InjurySeverity.minor,
    ),
]

HEALED_INJURIES: list[tuple[str, BodyRegion, BodySide, InjuryType, InjurySeverity]] = [
    ("Ушиб бедра", BodyRegion.quad, BodySide.left, InjuryType.bruise, InjurySeverity.minor),
    ("Растяжение икроножной", BodyRegion.calf, BodySide.left, InjuryType.muscle, InjurySeverity.minor),
    (
        "Перегрузка поясницы",
        BodyRegion.lower_back,
        BodySide.center,
        InjuryType.other,
        InjurySeverity.moderate,
    ),
    ("Вывих плеча", BodyRegion.shoulder, BodySide.right, InjuryType.joint, InjurySeverity.severe),
    ("Подвывих голеностопа", BodyRegion.ankle, BodySide.left, InjuryType.joint, InjurySeverity.minor),
]

# Болезни идут не через InjuryRecord, а флагом symptom в опросе
SYMPTOMS: list[tuple[SymptomType, str]] = [
    (SymptomType.illness, "ОРВИ, температура"),
    (SymptomType.fever, "Температура 37.8"),
    (SymptomType.sore_throat, "Болит горло"),
    (SymptomType.gastro, "Отравление"),
    (SymptomType.headache, "Головная боль второй день"),
    (SymptomType.other, "Укус клеща, сдал анализы"),
]

# Регионы, у которых реально есть зона на манекене (mobile/mannequinPaths.ts
# MANNEQUIN_ZONES) и подпись (mobile/i18n *.ts wellness.bodyMap.region.*).
# BodyRegion шире этого набора (knee/groin/.../ — есть у InjuryRecord), но
# карта боли умеет рисовать только эти: вне набора точка не найдёт зону и
# подпись останется непереведённым ключом. Руками в синхроне с клиентом.
MAPPED_PAIN_REGIONS: frozenset[BodyRegion] = frozenset(
    {
        BodyRegion.head,
        BodyRegion.chest,
        BodyRegion.forearm,
        BodyRegion.hand,
        BodyRegion.quad,
        BodyRegion.shin,
        BodyRegion.ankle,
        BodyRegion.upper_back,
        BodyRegion.lower_back,
        BodyRegion.glute,
        BodyRegion.hamstring,
        BodyRegion.calf,
    }
)

# Вес/рост (docs/plan-weight-tracking.md) — не из ТЗ, сид добавляет для
# демонстрации отчёта тренеру/врачу. height_cm — на AthleteProfile (типичный
# футбольный диапазон), weight_kg — дневная серия в WellnessEntry с трендом за
# окно, разреженная (не каждый день, как и в жизни), последний день всегда
# есть — он же уходит в AthleteProfile.weight_kg («последнее известное»,
# wellness_service._sync_latest_weight делает то же самое на реальных сабмитах).
# Целевой ИМТ привязан к архетипу нагрузки — не случайно: detrained (меньше
# нагрузки) тянет к избытку, overreaching (перегруз без восстановления) — к
# дефициту, остальным — норма с небольшим разбросом.
_BMI_TARGET_BY_LOAD: dict[str, float] = {
    "detrained": 30.5,  # центр чуть выше порога ожирения — для разнообразия демо-зон
    "overreaching": 19.5,
    "spike": 23.0,
    "steady": 23.0,
    "returning": 24.0,
}


def weight_plan_for_athlete(archetype: Archetype, rng: random.Random) -> tuple[int, float, float]:
    """(height_cm, вес в начале окна, вес сегодня) — линейный тренд между ними."""
    height_cm = rng.randint(168, 194)
    bmi_target = _BMI_TARGET_BY_LOAD.get(archetype.load, 23.0) + rng.uniform(-1.5, 1.5)
    height_m = height_cm / 100
    end_weight = round(bmi_target * height_m * height_m, 1)
    trend = rng.uniform(-3.0, 3.0)  # кг за всё окно — набор или сброс
    start_weight = round(end_weight - trend, 1)
    return height_cm, start_weight, end_weight


# Карта боли (pain_points): транзиентная мышечная боль без статуса InjuryRecord,
# самые частые зоны у футболиста при высоком soreness, не привязанные к активной травме.
SORENESS_POINTS: list[tuple[BodyRegion, BodySide]] = [
    (BodyRegion.quad, BodySide.left),
    (BodyRegion.quad, BodySide.right),
    (BodyRegion.calf, BodySide.left),
    (BodyRegion.calf, BodySide.right),
    (BodyRegion.hamstring, BodySide.left),
    (BodyRegion.hamstring, BodySide.right),
    (BodyRegion.lower_back, BodySide.center),
    (BodyRegion.upper_back, BodySide.center),
]

PAIN_NOTES: list[str | None] = [
    "Тянет на ускорениях",
    "Побаливает после вчерашней тренировки",
    "Ноет к вечеру",
    "После контакта в игре",
    "Было и раньше, не впервые",
    None,
    None,  # половина точек, без комментария, это нормально
]

DAY_COMMENTS: list[str] = [
    "Тяжело восстанавливаюсь после вчерашней нагрузки",
    "Спал плохо, сосед шумел",
    "Чувствую себя хорошо, готов к работе",
    "Небольшая усталость в ногах, в остальном норм",
    "Стресс из-за экзаменов, сплю мало",
    "Долго разминался сегодня",
]

# Самооценка выступления привязана к самочувствию, а не к тяжести сессии:
# тяжело ≠ плохо сыграл, иначе перфоманс просто дублирует RPE.
PERFORMANCE_BASE: dict[str, float] = {"green": 8.0, "yellow": 6.0, "red": 4.0, "mixed": 6.5}

# Базовый RPE по типу дня (до архетипных множителей)
BASE_RPE: dict[str, float] = {
    "Тренировка": 6.0,
    "Тренировка +": 7.5,
    "Предыгровая": 4.0,
    "Матч": 8.5,
    "Восстановление": 3.0,
}

# Границы подобраны так, чтобы взвешенная сумма (см. calculations.READINESS_WEIGHTS)
# гарантированно попадала в свою зону даже в худшем углу диапазона.
WELLNESS_BANDS: dict[str, dict[str, tuple[int, int]]] = {
    "green": {
        "sleep_quality": (8, 10),
        "energy": (8, 10),
        "mood": (8, 10),
        "stress": (1, 3),
        "soreness": (1, 3),
    },
    "yellow": {
        "sleep_quality": (6, 8),
        "energy": (6, 7),
        "mood": (6, 8),
        "stress": (3, 5),
        "soreness": (3, 5),
    },
    "red": {
        "sleep_quality": (2, 4),
        "energy": (2, 4),
        "mood": (3, 5),
        "stress": (7, 9),
        "soreness": (7, 9),
    },
}


def load_multiplier(kind: str, day: date, today: date) -> float:
    """Множитель нагрузки, зависящий от того, насколько день близок к «сегодня».

    Именно расхождение последней недели с предыдущими и разводит ACWR по зонам.
    """
    days_ago = (today - day).days
    if kind == "spike":
        return 2.6 if days_ago <= 6 else 0.95
    if kind == "overreaching":
        return 1.5 if days_ago <= 6 else 1.0
    if kind == "detrained":
        return 0.3 if days_ago <= 9 else 1.05
    if kind == "returning":
        # Пропуск двух недель, затем осторожное возвращение
        if days_ago <= 4:
            return 0.45
        if days_ago <= 16:
            return 0.0
        return 1.0
    return 1.0  # steady


def performance_for(wellness_kind: str, rng: random.Random) -> int:
    """Самооценка выступления 1–10 вокруг базы своего архетипа самочувствия."""
    base = PERFORMANCE_BASE[wellness_kind]
    return max(1, min(10, round(base + rng.uniform(-1.2, 1.2))))


def availability_timeline(
    archetype: Archetype, start: date, today: date, rng: random.Random
) -> list[tuple[date, AvailabilityStatus]]:
    """Точки смены статуса доступности за окно — из них считается Availability %."""
    points: list[tuple[date, AvailabilityStatus]] = [(start, AvailabilityStatus.full)]

    if archetype.injured:
        # Выбыл на травме, к сегодняшнему дню всё ещё недоступен
        points.append((today - timedelta(days=16), AvailabilityStatus.unavailable))
    elif archetype.load == "returning":
        points.append((today - timedelta(days=16), AvailabilityStatus.unavailable))
        points.append((today - timedelta(days=4), AvailabilityStatus.modified))
    elif archetype.load == "spike":
        points.append((today - timedelta(days=2), AvailabilityStatus.modified))
    else:
        # У части состава — короткие эпизоды ограниченного участия
        for _ in range(rng.randint(0, 2)):
            episode_start = start + timedelta(days=rng.randint(0, max(0, (today - start).days - 5)))
            points.append((episode_start, AvailabilityStatus.modified))
            points.append((episode_start + timedelta(days=rng.randint(2, 5)), AvailabilityStatus.full))

    # Одна запись на дату: последняя выигрывает (уникальный ключ athlete+date)
    unique: dict[date, AvailabilityStatus] = {}
    for day, status in points:
        if start <= day <= today:
            unique[day] = status
    return sorted(unique.items())


def wellness_band(kind: str, rng: random.Random) -> str:
    if kind != "mixed":
        return kind
    return rng.choices(["green", "yellow", "red"], weights=[6, 3, 1])[0]


def _cycle_log(
    athlete_id: uuid.UUID, day: date, *, on_period: bool = False, pain_level: int | None = None
) -> CycleLog:
    return CycleLog(athlete_id=athlete_id, date=day, on_period=on_period, pain_level=pain_level)


async def seed_cycle_for_athlete(
    db, athlete: User, today: date, *, pain_level: int = 7, audience: ConsentAudience = ConsentAudience.coach
) -> None:
    """Минимальный трекинг цикла (решение 2026-10-16) для ОДНОГО аккаунта: сегодня
    и два предыдущих дня отмечены как месячные, болевой порог сегодня, согласие
    на цикл (`audience` по умолчанию coach — её видят и coach, и medic, см.
    consent_service._AUDIENCE_RANK).

    Переиспользуется и `seed_cycle_demo()` ниже (демо-женщины в составе), и
    `seed_player.py --cycle` (реальный аккаунт, довключённый в демо-команду).
    """
    if await db.get(CycleSettings, athlete.id) is None:
        db.add(CycleSettings(user_id=athlete.id, average_cycle_length=28, average_period_length=5))
    for offset in (1, 2):
        db.add(_cycle_log(athlete.id, today - timedelta(days=offset), on_period=True))
    db.add(_cycle_log(athlete.id, today, on_period=True, pain_level=pain_level))
    await db.flush()
    db.add(
        DataConsent(
            athlete_id=athlete.id,
            scope=ConsentScope.cycle,
            audience=audience,
            policy_version=app_settings.consent_policy_version,
        )
    )
    await db.commit()


async def seed_cycle_demo(db, women: dict[str, User], today: date) -> None:
    """Цикл — отдельный блок от основного опроса (docs/plan-women-health-nutrition.md).

    audience=coach видит и coach, и medic (coach — старшая роль, см. consent_service.
    _AUDIENCE_RANK); audience=medic видит только medic. Под coach@demo.playerpro.local
    это даёт ровно одну видимую женщину, под medic@demo.playerpro.local — троих:
    · Соколова — месячные сегодня, болевой порог 7, audience=coach (видна обоим);
    · Орлова — месячные сегодня, болевой порог 4, audience=medic (видна только medic);
    · Громова — месячные сегодня, болевой порог 9, audience=medic (видна только medic);
    · Беляева — месячные отмечены, но согласия вообще НЕТ — скрыта и от coach, и от
      medic (проверка, что ensure_can_view_sensitive реально режет).
    """
    belyaeva = women["Марина Беляева"]

    for user in women.values():
        if await db.get(CycleSettings, user.id) is None:
            db.add(CycleSettings(user_id=user.id, average_cycle_length=28, average_period_length=5))
    await db.flush()

    # Общая функция, переиспользуется и seed_player.py --cycle
    await seed_cycle_for_athlete(
        db, women["Алина Соколова"], today, pain_level=7, audience=ConsentAudience.coach
    )
    await seed_cycle_for_athlete(
        db, women["Виктория Орлова"], today, pain_level=4, audience=ConsentAudience.medic
    )
    await seed_cycle_for_athlete(
        db, women["Екатерина Громова"], today, pain_level=9, audience=ConsentAudience.medic
    )

    # Беляева: месячные отмечены, но согласия не будет вообще
    for offset in (1, 2):
        db.add(_cycle_log(belyaeva.id, today - timedelta(days=offset), on_period=True))
    db.add(_cycle_log(belyaeva.id, today, on_period=True, pain_level=6))

    await db.commit()
    print(f"  Цикл: {len(women)} женщин в составе, согласие дано 3/{len(women)}")


# Всё, что ссылается на пользователя: (модель, колонка). Список обязан покрывать
# каждый FK на `users` — иначе --reset падает на ForeignKeyViolation. Добавил новую
# таблицу с user_id — допиши сюда, иначе сид перестанет пересоздаваться.
DEMO_OWNED: tuple[tuple[type, str], ...] = (
    (AppointmentRequest, "actor_id"),
    (Appointment, "athlete_id"),
    (AppointmentSlot, "specialist_id"),
    (DailyComment, "athlete_id"),
    (DailyComment, "author_id"),
    (DailyMetric, "athlete_id"),
    (Streak, "athlete_id"),
    (RpeEntry, "athlete_id"),
    (WellnessEntry, "athlete_id"),
    # История миграции ссылается на legacy-записи: удаляется раньше них.
    (AvailabilityChange, "athlete_id"),
    (AvailabilityChange, "actor_id"),
    (AvailabilityBaseline, "athlete_id"),
    (AvailabilityRecord, "athlete_id"),
    (AvailabilityRecord, "set_by"),
    (InjuryRecord, "athlete_id"),
    (InjuryRecord, "created_by"),
    (CycleLog, "athlete_id"),
    (CycleSettings, "user_id"),
    (FoodLogEntry, "athlete_id"),
    (FoodItem, "created_by"),  # только custom-продукты автора, у curated created_by=NULL
    (NutritionTarget, "user_id"),
    (WeightGoal, "user_id"),
    (WorkoutSession, "athlete_id"),
    (Workout, "owner_id"),
    (Exercise, "created_by"),
    (SeasonPlayerStats, "athlete_id"),
    (SeasonPlayerStats, "created_by"),
    (DataConsent, "athlete_id"),
    (PolicyConsent, "user_id"),
    (MedicalExam, "athlete_id"),
    (MedicalExam, "created_by"),
    (Notification, "user_id"),
    (AuditLog, "actor_id"),
    (Invitation, "invited_by"),
    (RefreshToken, "user_id"),
    (Attendance, "user_id"),
    (TeamMembership, "user_id"),
    (AthleteProfile, "user_id"),
)


async def wipe_demo(db) -> int:
    """Удаляет прошлый сид целиком: игроков демо-домена и все их данные.

    Порядок такой: сначала то, что ссылается на записи игрока (симптомы цикла,
    посещаемость событий), затем сами записи по DEMO_OWNED, и только потом users.
    """
    demo_ids = list((await db.execute(select(User.id).where(User.email.like(f"%@{DEMO_DOMAIN}")))).scalars())
    if not demo_ids:
        return 0

    demo_events = list((await db.execute(select(Event.id).where(Event.created_by.in_(demo_ids)))).scalars())
    if demo_events:
        await db.execute(delete(Attendance).where(Attendance.event_id.in_(demo_events)))
        await db.execute(delete(RpeEntry).where(RpeEntry.event_id.in_(demo_events)))
        await db.execute(delete(Event).where(Event.id.in_(demo_events)))

    # Детали опроса имеют FK без ondelete и удаляются до wellness_entries.
    demo_wellness = list(
        (await db.execute(select(WellnessEntry.id).where(WellnessEntry.athlete_id.in_(demo_ids)))).scalars()
    )
    if demo_wellness:
        await db.execute(delete(PainPoint).where(PainPoint.entry_id.in_(demo_wellness)))
        await db.execute(delete(RecoveryMethodLog).where(RecoveryMethodLog.entry_id.in_(demo_wellness)))

    for model, column in DEMO_OWNED:
        await db.execute(delete(model).where(getattr(model, column).in_(demo_ids)))

    await db.execute(delete(User).where(User.id.in_(demo_ids)))
    await db.commit()
    return len(demo_ids)


async def get_or_create_org_team(db) -> tuple[Organization, Team]:
    org = (await db.execute(select(Organization).where(Organization.name == ORG_NAME))).scalar_one_or_none()
    if org is None:
        org = Organization(name=ORG_NAME, timezone="Europe/Moscow", locale="ru")
        db.add(org)
        await db.flush()

    team = (
        await db.execute(select(Team).where(Team.org_id == org.id, Team.name == TEAM_NAME))
    ).scalar_one_or_none()
    if team is None:
        team = Team(org_id=org.id, name=TEAM_NAME, sport="football")
        db.add(team)
        await db.flush()
    return org, team


def name_parts(full: str) -> dict[str, str]:
    """ROSTER задан как «Имя Фамилия»; в БД ФИО лежит раздельными полями."""
    first, last = full.split(" ", 1)
    return {"first_name": first, "last_name": last}


async def ensure_coach(db, org: Organization, team: Team) -> User:
    """Демо-тренер + подключение уже существующих админов организации к команде."""
    coach = (await db.execute(select(User).where(User.email == COACH_EMAIL))).scalar_one_or_none()
    if coach is None:
        coach = User(
            org_id=org.id,
            **name_parts("Валерий Демин"),
            email=COACH_EMAIL,
            global_role=GlobalRole.admin,
            status=UserStatus.active,
            email_verified=True,
        )
        db.add(coach)
        await db.flush()

    # Чтобы Squad Status открывался и под уже заведёнными аккаунтами организации
    staff = list(
        (
            await db.execute(
                select(User).where(
                    User.org_id == org.id, User.global_role.in_([GlobalRole.admin, GlobalRole.staff])
                )
            )
        ).scalars()
    )
    for member in staff:
        exists = await db.get(TeamMembership, (member.id, team.id))
        if exists is None:
            db.add(TeamMembership(user_id=member.id, team_id=team.id, team_role=TeamRole.head_coach))
    await db.flush()
    return coach


async def ensure_medic(db, org: Organization, team: Team) -> User:
    """Демо-врач — отдельный логин с team_role=medic (ensure_coach выше заводит
    всех admin/staff как head_coach, этой роли там взяться не может)."""
    medic = (await db.execute(select(User).where(User.email == MEDIC_EMAIL))).scalar_one_or_none()
    if medic is None:
        medic = User(
            org_id=org.id,
            **name_parts("Ольга Киреева"),
            email=MEDIC_EMAIL,
            global_role=GlobalRole.staff,
            status=UserStatus.active,
            email_verified=True,
        )
        db.add(medic)
        await db.flush()
    if await db.get(TeamMembership, (medic.id, team.id)) is None:
        db.add(TeamMembership(user_id=medic.id, team_id=team.id, team_role=TeamRole.medic))
    await db.flush()
    return medic


def slugify(name: str, index: int) -> str:
    table = str.maketrans(
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
        "abvgdeejzijklmnoprstufhccss_y_eua",
    )
    return f"{name.split()[0].lower().translate(table)}{index:02d}"


async def seed(days: int, reset: bool, seed_value: int) -> None:
    rng = random.Random(seed_value)
    today = date.today()
    start = today - timedelta(days=days - 1)

    async with AsyncSessionLocal() as db:
        if reset:
            removed = await wipe_demo(db)
            print(f"  Снесено демо-игроков прошлого сида: {removed}")

        org, team = await get_or_create_org_team(db)
        coach = await ensure_coach(db, org, team)
        await ensure_medic(db, org, team)
        print(f"  Организация: {org.name} ({org.id})")
        print(f"  Команда:     {team.name} ({team.id})")

        # --- Игроки ---
        athletes: list[tuple[User, Archetype, int, float, float]] = []
        women: dict[str, User] = {}  # имя → User, для seed_cycle_demo() ниже
        for index, ((name, position), archetype) in enumerate(zip(ROSTER, ARCHETYPES, strict=True)):
            email = f"{slugify(name, index)}@{DEMO_DOMAIN}"
            user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if user is None:
                user = User(
                    org_id=org.id,
                    **name_parts(name),
                    email=email,
                    global_role=GlobalRole.player,
                    status=UserStatus.active,
                    email_verified=True,
                    locale="ru",
                )
                db.add(user)
                await db.flush()
            if await db.get(TeamMembership, (user.id, team.id)) is None:
                db.add(TeamMembership(user_id=user.id, team_id=team.id, team_role=TeamRole.athlete))
            profile = await db.get(AthleteProfile, user.id)
            sex = Sex.female if name in FEMALE_NAMES else Sex.not_specified
            height_cm, start_weight, end_weight = weight_plan_for_athlete(archetype, rng)
            if profile is None:
                db.add(
                    AthleteProfile(
                        user_id=user.id,
                        position=position,
                        sex=sex,
                        baseline_resting_hr=rng.randint(48, 60),
                        birthdate=date(rng.randint(1994, 2006), rng.randint(1, 12), rng.randint(1, 28)),
                        height_cm=height_cm,
                        weight_kg=end_weight,
                    )
                )
                # body_metrics — спецкатегория (ensure_can_view_sensitive): без
                # согласия вес/ИМТ останутся null и в профиле, и в отчёте, что
                # бы мы сюда ни насыпали (docs/plan-weight-tracking.md). Не все
                # дают согласие — оставляем ~15% без него, та же реалистичность,
                # что у cycle (3 из 4 женщин, см. seed_cycle_demo). audience=coach
                # — старший ранг, открывает и coach, и medic (consent_service.
                # _AUDIENCE_RANK), иначе на демо-тренере ничего бы не было видно.
                if rng.random() < 0.85:
                    db.add(
                        DataConsent(
                            athlete_id=user.id,
                            scope=ConsentScope.body_metrics,
                            audience=ConsentAudience.coach,
                            policy_version=app_settings.consent_policy_version,
                        )
                    )
            else:
                if profile.sex != sex and name in FEMALE_NAMES:
                    # Профиль уже существовал из сида до этого изменения —
                    # довключаем sex=female, не трогая остальные поля и не
                    # плодя дубль профиля.
                    profile.sex = sex
                if profile.height_cm is None:
                    profile.height_cm, profile.weight_kg = height_cm, end_weight
            if name in FEMALE_NAMES:
                women[name] = user
            athletes.append((user, archetype, height_cm, start_weight, end_weight))
        await db.flush()
        print(f"  Игроков в составе: {len(athletes)} (из них женщин: {len(women)})")

        # --- Командные события: вся история + ближайшая неделя вперёд ---
        events: dict[date, Event] = {}
        for offset in range(days + FUTURE_DAYS):
            day = start + timedelta(days=offset)
            plan = MICROCYCLE[day.weekday()]
            if plan is None:
                continue
            event_type, duration, title = plan
            event = Event(
                team_id=team.id,
                type=event_type,
                title=title,
                planned_start=datetime.combine(day, time(18, 0), tzinfo=UTC),
                planned_duration_min=duration,
                created_by=coach.id,
            )
            db.add(event)
            events[day] = event
        await db.flush()
        print(f"  Событий за период: {len(events)}")

        # --- RPE, wellness, посещаемость ---
        rpe_count = 0
        wellness_count = 0
        for user, archetype, _height_cm, start_weight, end_weight in athletes:
            band_for_athlete = archetype.wellness
            # Выбираем травму один раз на игрока (не на день), чтобы карта боли
            # за разные дни указывала на ту же зону, что и итоговый InjuryRecord.
            injury_choice = rng.choice(ACTIVE_INJURIES) if archetype.injured else None
            for offset in range(days):
                day = start + timedelta(days=offset)
                event = events.get(day)

                # RPE — только в дни с сессией и с учётом архетипа нагрузки
                if event is not None:
                    multiplier = load_multiplier(archetype.load, day, today)
                    if multiplier > 0 and rng.random() > 0.06:  # 6% пропусков сессии
                        base = BASE_RPE[event.title or "Тренировка"]
                        exertion = round(base * multiplier + rng.uniform(-0.7, 0.7))
                        exertion = max(1, min(10, exertion))
                        duration = max(
                            20,
                            round(event.planned_duration_min * min(1.5, multiplier) + rng.randint(-8, 8)),
                        )
                        db.add(
                            RpeEntry(
                                athlete_id=user.id,
                                event_id=event.id,
                                date=day,
                                exertion=exertion,
                                performance=performance_for(archetype.wellness, rng),
                                duration_min=duration,
                                session_load=exertion * duration,
                                is_late=rng.random() < 0.1,
                            )
                        )
                        rpe_count += 1
                        db.add(
                            Attendance(event_id=event.id, user_id=user.id, status=AttendanceStatus.present)
                        )
                        # Перегруженные — на двухразовых: RPE упирается в 10, поэтому
                        # объём добирается второй сессией, как в реальном микроцикле
                        if archetype.load == "spike" and (today - day).days <= 6:
                            extra_duration = rng.randint(40, 60)
                            extra_exertion = rng.randint(5, 7)
                            db.add(
                                RpeEntry(
                                    athlete_id=user.id,
                                    event_id=None,
                                    date=day,
                                    exertion=extra_exertion,
                                    performance=performance_for(archetype.wellness, rng),
                                    duration_min=extra_duration,
                                    session_load=extra_exertion * extra_duration,
                                )
                            )
                            rpe_count += 1
                    else:
                        db.add(Attendance(event_id=event.id, user_id=user.id, status=AttendanceStatus.absent))

                # Wellness — почти каждый день, 12% пропусков (для флага «нет опроса»)
                if rng.random() < 0.12:
                    continue
                band = WELLNESS_BANDS[wellness_band(band_for_athlete, rng)]
                profile = await db.get(AthleteProfile, user.id)
                baseline = profile.baseline_resting_hr if profile else 55
                has_symptom = rng.random() < 0.03
                symptom_type, symptom_details = rng.choice(SYMPTOMS) if has_symptom else (None, None)
                soreness_val = rng.randint(*band["soreness"])
                is_injury_day = archetype.injured and (today - day).days <= 16
                # Вес — разреженно (не каждый день), последний день окна всегда
                # отмечен — он же синхронизируется в AthleteProfile.weight_kg ниже.
                progress = offset / (days - 1) if days > 1 else 1
                trend_weight = start_weight + (end_weight - start_weight) * progress
                is_last_day = offset == days - 1
                weight_today = (
                    round(trend_weight + rng.uniform(-0.4, 0.4), 1)
                    if is_last_day or rng.random() < 0.45
                    else None
                )
                entry = WellnessEntry(
                    athlete_id=user.id,
                    date=day,
                    mood=rng.randint(*band["mood"]),
                    energy=rng.randint(*band["energy"]),
                    sleep_quality=rng.randint(*band["sleep_quality"]),
                    sleep_hours=round(rng.uniform(5.5, 9.0), 1),
                    stress=rng.randint(*band["stress"]),
                    soreness=soreness_val,
                    injury=is_injury_day,
                    injury_area=injury_choice[1] if is_injury_day and injury_choice else None,
                    injury_type=injury_choice[3] if is_injury_day and injury_choice else None,
                    # Тот же заголовок, что уйдёт в InjuryRecord.type ниже: иначе
                    # enum «Другое» в отчёте ничего не объясняет (см. Укус клеща).
                    injury_details=injury_choice[0] if is_injury_day and injury_choice else None,
                    symptom=has_symptom,
                    symptom_type=symptom_type,
                    symptom_details=symptom_details,
                    resting_hr=baseline + rng.randint(-4, 9),
                    weight_kg=weight_today,
                    comment=rng.choice(DAY_COMMENTS) if rng.random() < 0.15 else None,
                )
                # Карта боли: точка на зоне активной травмы, либо (при высоком
                # soreness, без травмы) транзиентная мышечная боль, деталь для
                # medic/coach, в Readiness не участвует (см. PainPoint docstring).
                if is_injury_day and injury_choice and injury_choice[1] in MAPPED_PAIN_REGIONS:
                    entry.pain_points.append(
                        PainPoint(
                            region=injury_choice[1],
                            side=injury_choice[2],
                            severity=min(10, soreness_val + rng.randint(0, 2)),
                            note=rng.choice(PAIN_NOTES),
                        )
                    )
                elif soreness_val >= 7 and rng.random() < 0.6:
                    region, side = rng.choice(SORENESS_POINTS)
                    entry.pain_points.append(
                        PainPoint(
                            region=region, side=side, severity=soreness_val, note=rng.choice(PAIN_NOTES)
                        )
                    )
                db.add(entry)
                wellness_count += 1

            # Доступность: пишем точки смены статуса за всё окно. summary_90d наследует
            # статус от последней записи, поэтому одной записи на сегодня мало —
            # процент получился бы бинарным (0 или 100).
            for change_day, status in availability_timeline(archetype, start, today, rng):
                db.add(
                    AvailabilityRecord(athlete_id=user.id, date=change_day, status=status, set_by=coach.id)
                )
            if archetype.injured and injury_choice:
                title, region, side, injury_type, severity = injury_choice
                db.add(
                    InjuryRecord(
                        athlete_id=user.id,
                        type=title,
                        body_region=region,
                        body_side=side,
                        injury_type=injury_type,
                        severity=severity,
                        start_date=today - timedelta(days=16),
                        status=InjuryStatus.active,
                        created_by=coach.id,
                    )
                )

        # Закрытые травмы в прошлом — чтобы раздел показывал историю и «горячие зоны»
        for user, *_ in rng.sample(athletes, 6):
            title, region, side, injury_type, severity = rng.choice(HEALED_INJURIES)
            started = today - timedelta(days=rng.randint(25, 80))
            db.add(
                InjuryRecord(
                    athlete_id=user.id,
                    type=title,
                    body_region=region,
                    body_side=side,
                    injury_type=injury_type,
                    severity=severity,
                    start_date=started,
                    end_date=started + timedelta(days=rng.randint(5, 21)),
                    status=InjuryStatus.closed,
                    created_by=coach.id,
                )
            )

        await db.commit()
        print(f"  RPE-записей: {rpe_count}, wellness-записей: {wellness_count}")

        await seed_cycle_demo(db, women, today)

        # --- Пересчёт DailyMetric (та же функция, что и в ночном пересчёте) ---
        total = 0
        for user, *_ in athletes:
            total += await analytics_service.recalc_athlete(db, user.id, end_date=today, commit=False)
        await db.commit()
        print(f"  Пересчитано дней метрик: {total}")

        await report(db, team.id, today)


async def report(db, team_id: uuid.UUID, today: date) -> None:
    """Печатает итоговое распределение — чтобы сразу видеть, что дашборду есть что показать."""
    from app.services import dashboard_service

    squad = await dashboard_service.squad_status(db, team_id, today)
    load_zones: dict[str, int] = {}
    readiness_zones: dict[str, int] = {}
    for player in squad.players:
        load_zones[player.load_zone] = load_zones.get(player.load_zone, 0) + 1
        key = player.readiness_zone or "нет опроса"
        readiness_zones[key] = readiness_zones.get(key, 0) + 1

    print("\n  Squad Status на сегодня:")
    print(f"    зоны нагрузки (ACWR): {load_zones}")
    print(f"    зоны готовности:      {readiness_zones}")
    print("\n  Топ-5 строк дашборда (как их отдаёт сервер):")
    for player in squad.players[:5]:
        acwr = f"{player.acwr:.2f}" if player.acwr is not None else "—"
        print(
            f"    {player.name:<20} readiness={str(player.readiness or '—'):>4}"
            f" ({player.readiness_zone or 'нет'})  ACWR={acwr:>5} ({player.load_zone})"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Демо-данные PlayerPro")
    parser.add_argument("--days", type=int, default=30, help="глубина истории в днях (по умолчанию 30)")
    parser.add_argument("--reset", action="store_true", help="снести прошлый сид перед заливкой")
    parser.add_argument("--seed", type=int, default=20260807, help="зерно ГПСЧ для воспроизводимости")
    args = parser.parse_args()

    print(f"Сид демо-данных: {args.days} дн., reset={args.reset}")
    asyncio.run(seed(days=args.days, reset=args.reset, seed_value=args.seed))
    print(f"\nГотово. Вход тренером: {COACH_EMAIL} (код придёт в ответе /auth/otp/request, DEBUG=true)")
    print(f"       Вход врачом:   {MEDIC_EMAIL} — только под ним видна полная витрина цикла")


if __name__ == "__main__":
    main()
