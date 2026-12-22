import enum


class GlobalRole(str, enum.Enum):
    admin = "admin"
    staff = "staff"
    player = "player"


class TeamRole(str, enum.Enum):
    head_coach = "head_coach"
    coach = "coach"
    fitness_coach = "fitness_coach"
    medic = "medic"
    rehab_specialist = "rehab_specialist"
    masseur = "masseur"
    athlete = "athlete"


COACH_ROLES = {TeamRole.head_coach, TeamRole.coach, TeamRole.fitness_coach}
MEDICAL_ROLES = {TeamRole.medic, TeamRole.rehab_specialist, TeamRole.masseur}
STAFF_ROLES = COACH_ROLES | MEDICAL_ROLES
GLOBAL_ROLE_FOR = dict.fromkeys(STAFF_ROLES, GlobalRole.staff) | {TeamRole.athlete: GlobalRole.player}


class Sex(str, enum.Enum):
    """Самодекларация. Нужна как входной параметр (цикл-трекинг), не как обязательное поле."""

    female = "female"
    male = "male"
    not_specified = "not_specified"


class ConsentScope(str, enum.Enum):
    """Гранулярность согласия: питание не открывает цикл и наоборот."""

    cycle = "cycle"
    nutrition = "nutrition"
    # Устаревшее согласие: сохраняется для истории и старых клиентов,
    # видимость роста/веса/ИМТ/цели теперь определяется командной ролью.
    body_metrics = "body_metrics"


class ConsentAudience(str, enum.Enum):
    """Кому игрок открыл данные. Уровни вложены: coach видит всё, что видит medic."""

    none = "none"
    medic = "medic"
    coach = "coach"


class PolicyConsentKind(str, enum.Enum):
    """Юридический гейт при регистрации (152-ФЗ): бинарное принял/не принял,
    без audience-лестницы — не путать с ConsentScope/ConsentAudience (DataConsent)."""

    terms = "terms"
    health_data = "health_data"


class MealType(str, enum.Enum):
    breakfast = "breakfast"
    lunch = "lunch"
    dinner = "dinner"
    snack = "snack"


class FoodSource(str, enum.Enum):
    """Откуда продукт. custom виден только автору, остальное — всем."""

    curated = "curated"  # собственный выверенный справочник
    open_food_facts = "open_food_facts"  # импорт из открытого дампа (ODbL)
    custom = "custom"  # добавлен пользователем


class FoodCategory(str, enum.Enum):
    meat = "meat"
    fish = "fish"
    dairy = "dairy"
    eggs = "eggs"
    grain = "grain"
    vegetable = "vegetable"
    fruit = "fruit"
    nuts = "nuts"
    sweets = "sweets"
    drinks = "drinks"
    supplements = "supplements"
    dish = "dish"  # готовое блюдо
    other = "other"


class CustomFoodKind(str, enum.Enum):
    """Почему продукта нет в справочнике — это подсказка для будущей модерации:
    домашнюю еду в общий каталог не переносят, а новинку с рынка стоит проверить."""

    homemade = "homemade"  # домашняя еда, рецепт
    new_product = "new_product"  # новый продукт на рынке
    restaurant = "restaurant"  # блюдо из заведения/столовой
    other = "other"


class UserStatus(str, enum.Enum):
    pending = "pending"
    active = "active"
    blocked = "blocked"
    # «Надгробие» после удаления аккаунта (docs/plan-legal-texts.md): ПДн стёрты,
    # строка остаётся ради чужих событий и audit_logs.actor_id. Колонка String(16)
    # без CHECK, поэтому новое значение миграции не требует.
    deleted = "deleted"


class EventType(str, enum.Enum):
    training = "training"
    match = "match"
    individual = "individual"
    other = "other"


class AttendanceStatus(str, enum.Enum):
    present = "present"
    absent = "absent"
    excused = "excused"


class AvailabilityStatus(str, enum.Enum):
    full = "full"
    modified = "modified"
    unavailable = "unavailable"


class InjurySeverity(str, enum.Enum):
    minor = "minor"
    moderate = "moderate"
    severe = "severe"


class InjuryStatus(str, enum.Enum):
    active = "active"
    recovering = "recovering"
    closed = "closed"


class StreakType(str, enum.Enum):
    wellness = "wellness"
    rpe = "rpe"


class MedicalExamKind(str, enum.Enum):
    """УМО (Углублённое медицинское обследование) / ТМО (Текущий медицинский
    осмотр) — docs/plan-medical-exams.md. Один тип на оба вида, не две таблицы."""

    umo = "umo"
    tmo = "tmo"


class InvitationStatus(str, enum.Enum):
    pending = "pending"
    accepted = "accepted"
    declined = "declined"
    revoked = "revoked"
    expired = "expired"


class BodyRegion(str, enum.Enum):
    """Фиксированный набор зон тела для карты боли и структурированной травмы/симптома."""

    head = "head"
    neck = "neck"
    shoulder = "shoulder"
    upper_back = "upper_back"
    lower_back = "lower_back"
    chest = "chest"
    abdomen = "abdomen"
    elbow = "elbow"
    forearm = "forearm"
    wrist = "wrist"
    hand = "hand"
    hip = "hip"
    glute = "glute"
    groin = "groin"
    quad = "quad"
    hamstring = "hamstring"
    knee = "knee"
    calf = "calf"
    shin = "shin"
    ankle = "ankle"
    foot = "foot"


class BodySide(str, enum.Enum):
    left = "left"
    right = "right"
    center = "center"


class InjuryType(str, enum.Enum):
    muscle = "muscle"
    joint = "joint"
    ligament = "ligament"
    tendon = "tendon"
    bone = "bone"
    bruise = "bruise"
    other = "other"


class SymptomType(str, enum.Enum):
    illness = "illness"
    fever = "fever"
    cough = "cough"
    sore_throat = "sore_throat"
    headache = "headache"
    gastro = "gastro"
    fatigue = "fatigue"
    other = "other"


class RecoveryMethod(str, enum.Enum):
    """Восстановительные процедуры вчера — закрытый список, деталь для medic/coach,
    на Readiness не влияет."""

    massage = "massage"
    compression = "compression"
    cryo_compression = "cryo_compression"
    physio = "physio"


class NotificationType(str, enum.Enum):
    """Колокольчик (docs/plan-notifications.md). Текст собирает клиент по коду."""

    # Тренеру и врачу
    athlete_injury = "athlete_injury"
    athlete_illness = "athlete_illness"
    athlete_pain = "athlete_pain"
    athlete_risk = "athlete_risk"
    athlete_birthday = "athlete_birthday"
    # Спортсмену
    event_created = "event_created"
    event_updated = "event_updated"
    event_cancelled = "event_cancelled"
    rpe_reminder = "rpe_reminder"
    wellness_reminder = "wellness_reminder"
    availability_changed = "availability_changed"
    appointment_booked = "appointment_booked"
    appointment_cancelled = "appointment_cancelled"
    team_invitation = "team_invitation"


class ExerciseSource(str, enum.Enum):
    """Откуда упражнение. custom зарезервирован под будущие личные/клубные
    упражнения — сегодня не используется, заводим сразу, чтобы не делать
    вторую миграцию (см. docs/plan-exercise-catalog.md)."""

    exercises_dataset = "exercises_dataset"
    custom = "custom"


class ExerciseBodyPart(str, enum.Enum):
    """Категория упражнения по части тела (для подбора упражнения).

    НЕ ТО ЖЕ САМОЕ, что BodyRegion (карта боли/травмы) — там анатомическая точка
    боли у игрока, здесь категория упражнения в справочнике. Разные сущности,
    разный смысл, не смешивать."""

    back = "back"
    cardio = "cardio"
    chest = "chest"
    lower_arms = "lower_arms"
    lower_legs = "lower_legs"
    neck = "neck"
    shoulders = "shoulders"
    upper_arms = "upper_arms"
    upper_legs = "upper_legs"
    waist = "waist"


class WorkoutItemMode(str, enum.Enum):
    """Как задаётся цель упражнения в шаблоне тренировки (docs/plan-workout-builder.md).

    reps: подходы × повторы, вес опционален; time: подходы × секунды (планка, кардио).
    """

    reps = "reps"
    time = "time"
