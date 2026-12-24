// Типы зеркалят Pydantic-схемы бэкенда буквально (имена полей — snake_case, как
// в JSON по проводу), тот же принцип, что у mobile/src/api/types.ts. Схемы см.
// backend/app/schemas/{auth,team,dashboard,metric,rpe}.py — при расхождении бэкенд
// главнее.

export type GlobalRole = "admin" | "staff" | "player";
export type TeamRole = "head_coach" | "coach" | "fitness_coach" | "medic" | "rehab_specialist" | "masseur" | "athlete";
export type Zone = "green" | "yellow" | "red";
export type MetricZone = Zone | "no_data" | "undertraining" | "optimal" | "overreaching" | "high_risk";
export type AvailabilityStatus = "full" | "modified" | "unavailable";

export interface Team {
  id: string;
  org_id: string;
  name: string;
  sport: string | null;
  short_name: string | null;
}

// Состав команды + перевод между командами (docs/plan-player-transfer.md).
// Только admin: эндпоинты требуют require_org_admin_for_teams на бэкенде.
export interface TeamMember {
  avatar_url?: string | null;
  user_id: string;
  name: string;
  team_role: TeamRole;
  since: string;
}

export interface TransferPayload {
  to_team_id: string;
  team_role?: TeamRole;
  reason?: string;
}

export interface Membership {
  team_id: string;
  team_name: string;
  team_role: TeamRole;
}

export interface Me {
  id: string;
  last_name: string;
  first_name: string;
  middle_name: string;
  global_role: GlobalRole;
  org_id: string | null;
  email: string | null;
  phone: string | null;
  teams: Membership[];
  // Юридический гейт онбординга (152-ФЗ ст. 9/10) — заполняется в мобильном
  // приложении при первом входе; backend/app/api/deps.py:require_consented
  // требует оба флага на каждый эндпоинт кроме /auth/* и /consent/*.
  terms_accepted: boolean;
  health_consent_accepted: boolean;
}

// ------------------------------------------------------------ Squad Status

export interface DailyComment {
  author_role?: TeamRole | null;
  author: string;
  mine: boolean;
  text: string;
}

export interface SquadPlayer {
  daily_comments?: DailyComment[] | null;
  avatar_url?: string | null;
  athlete_id: string;
  name: string;
  is_birthday?: boolean;
  position: string | null;
  readiness: number | null;
  readiness_zone: Zone | null;
  acwr: number | null;
  load_zone: MetricZone;
  daily_load: number;
  load_7d: number;
  performance_7d: number | null;
  availability: AvailabilityStatus | null;
  icd10_code?: string | null;
  restrictions?: {
    direction: "medical" | "coaching";
    status: "modified" | "unavailable";
    comment: string | null;
  }[];
  availability_percent: number | null;
  wellness_filled: boolean;
  active_injury: boolean;
  hr_flag: boolean;
  // Только если дано согласие уровня coach — иначе всегда false (как и у
  // игроков без цикл-трекинга), см. docs/plan-women-health-nutrition.md.
  on_period: boolean;
}

export interface SquadStatus {
  can_upload_avatars?: boolean;
  team_id: string;
  date: string;
  today: string;
  is_today?: boolean;
  players: SquadPlayer[];
}

// ------------------------------------------------------------ Team summary

export interface MetricGauge {
  value: number | null;
  scale_max: number;
  zone: MetricZone;
  covered: number;
  total: number;
  distribution: Record<string, number>;
}

export interface WellnessReport {
  filled: number;
  total: number;
  avg_sleep_quality: number | null;
  avg_energy: number | null;
  avg_mood: number | null;
  avg_stress: number | null;
  avg_soreness: number | null;
  avg_sleep_hours: number | null;
  with_pain: number;
  with_injury_flag: number;
  with_symptom_flag: number;
  missing: string[];
}

export interface DashboardEvent {
  id: string;
  type: "training" | "match" | "individual" | "other";
  title: string | null;
  planned_start: string;
  planned_duration_min: number;
  present: number;
  absent: number;
  rpe_filled: number;
  avg_exertion: number | null;
  avg_load: number | null;
}

export type AlertReason =
  | "low_readiness"
  | "low_sleep"
  | "low_energy"
  | "low_mood"
  | "high_stress"
  | "high_soreness"
  | "high_load"
  | "rising_load"
  | "undertraining"
  | "injury"
  | "unavailable"
  | "hr_flag"
  | "no_survey";

export interface TeamAlert {
  athlete_id: string;
  name: string;
  severity: "risk" | "caution";
  reasons: AlertReason[];
}

export interface TeamSummary {
  team_id: string;
  team_name: string;
  date: string;
  squad_size: number;
  readiness: MetricGauge;
  load: MetricGauge;
  performance: MetricGauge;
  availability: MetricGauge;
  wellness: WellnessReport;
  past_events: DashboardEvent[];
  upcoming_events: DashboardEvent[];
  alerts: TeamAlert[];
}

// ------------------------------------------------------------ Athlete report

export interface DailyMetric {
  athlete_id: string;
  date: string;
  daily_load: number;
  ewma_acute: number | null;
  ewma_chronic: number | null;
  acwr: number | null;
  load_zone: MetricZone;
  readiness: number | null;
  readiness_zone: Zone | null;
  hr_flag: boolean;
  unavailable_flag: boolean;
}

export interface ReadinessComponent {
  key: "sleep_quality" | "energy" | "mood" | "soreness" | "stress";
  value: number;
  normalized: number;
  weight: number;
  contribution: number;
  deficit: number;
}

export interface ReadinessBreakdown {
  date: string;
  components: ReadinessComponent[];
  hr_modifier: number;
  hr_flag: boolean;
  injury: boolean;
  symptom: boolean;
  unavailable_flag: boolean;
  score: number;
  zone: Zone;
}

export interface ReadinessBreakdownAverage {
  date_from: string;
  date_to: string;
  days_with_data: number;
  components: ReadinessComponent[];
  avg_score: number | null;
}

// Зоны тела карты боли и структурированной травмы/симптома — буквально
// backend/app/models/enums.py (BodyRegion/BodySide/InjuryType/SymptomType/
// RecoveryMethod), см. docs/plan-web-day-detail.md.
export type BodyRegion =
  | "head"
  | "neck"
  | "shoulder"
  | "upper_back"
  | "lower_back"
  | "chest"
  | "abdomen"
  | "elbow"
  | "forearm"
  | "wrist"
  | "hand"
  | "hip"
  | "glute"
  | "groin"
  | "quad"
  | "hamstring"
  | "knee"
  | "calf"
  | "shin"
  | "ankle"
  | "foot";

export type BodySide = "left" | "right" | "center";

export type InjuryType = "muscle" | "joint" | "ligament" | "tendon" | "bone" | "bruise" | "other";

export type SymptomType =
  | "illness"
  | "fever"
  | "cough"
  | "sore_throat"
  | "headache"
  | "gastro"
  | "fatigue"
  | "other";

export type RecoveryMethod = "massage" | "compression" | "cryo_compression" | "physio";

export interface PainPoint {
  region: BodyRegion;
  side: BodySide;
  severity: number;
  note: string | null;
}

// Полная форма WellnessOut (backend/app/schemas/wellness.py). До
// docs/plan-web-day-detail.md (2026-10-15) injury_details/symptom_details/comment/
// pain_points сюда намеренно не включались — тренерский веб-кабинет их не показывал
// (см. docs/plan-web-admin.md, «Персональные и медицинские данные»). Решение
// отменено по запросу пользователя: доступ — паритет с мобилкой, без разграничения
// coach/medic (ensure_can_view_athlete, без изменений в core/authz.py).
export interface WellnessEntry {
  id: string;
  athlete_id: string;
  date: string;
  mood: number;
  energy: number;
  sleep_quality: number;
  sleep_hours: number | null;
  stress: number;
  soreness: number;
  injury: boolean;
  injury_details: string | null;
  injury_area: BodyRegion | null;
  injury_type: InjuryType | null;
  symptom: boolean;
  symptom_details: string | null;
  symptom_type: SymptomType | null;
  resting_hr: number | null;
  // Вес доступен штабу команды; null — не заполнено или нет роли штаба.
  weight_kg: number | null;
  comment: string | null;
  pain_points: PainPoint[];
  recovery_methods: RecoveryMethod[];
}

export type BmiZone = "no_data" | "underweight" | "normal" | "overweight" | "obese";

// GET /users/athletes/{id}/profile (docs/plan-weight-tracking.md) — height_cm/
// weight_kg/bmi скрыты от admin без командной роли; штабу видны без согласия.
// bmi_zone при отсутствии ИМТ — "no_data".
export interface AthleteProfile {
  user_id: string;
  position: string | null;
  height_cm: number | null;
  weight_kg: number | null;
  bmi: number | null;
  bmi_zone: BmiZone;
}

// Цель по весу (docs/plan-weight-tracking.md, «Дополнение: цель веса») —
// только чтение на вебе (штаб не ставит цель), видимость как у веса.
export interface WeightGoal {
  start_weight_kg: number;
  target_weight_kg: number;
  updated_at: string;
}

// Цикл (docs/plan-women-health-nutrition.md) — минимальный трекинг (решение
// 2026-10-16): только отметка дня и болевой порог. Спецкатегория персданных,
// доступ по согласию игрока (ensure_can_view_sensitive). Витрина одна для coach
// и medic — детализации не осталось скрывать.
export interface CycleStaffView {
  athlete_id: string;
  date: string;
  on_period: boolean;
  pain_level: number | null;
}

export interface RpeEntry {
  id: string;
  athlete_id: string;
  event_id: string | null;
  date: string;
  exertion: number;
  performance: number;
  duration_min: number;
  session_load: number;
  is_late: boolean;
}

// ------------------------------------------------------------ УМО/ТМО

export type MedicalExamKind = "umo" | "tmo";

export interface MedicalExam {
  id: string;
  athlete_id: string;
  kind: MedicalExamKind;
  passed_date: string;
  valid_until: string;
  created_by: string;
  created_at: string;
}

export interface MedicalExams {
  exams: MedicalExam[];
  current_umo: MedicalExam | null;
  current_tmo: MedicalExam | null;
}

// ------------------------------------------------------- Паспорт игрока

// Справочник метрик спорта (backend/app/schemas/season_stats.py) — ключи,
// подписи — словарь на клиенте (src/lib/seasonStatLabels.ts), не тут.
export interface SportMetricDef {
  key: string;
  category_key: string;
  unit: "percent" | null;
  pct_of_key: string | null;
  on_radar_default: boolean;
  radar_max: number | null;
  sort_order: number;
}

export interface SeasonStatMetricValue {
  key: string;
  value: number;
  per_90: number | null;
  pct: number | null;
}

export interface SeasonStat {
  id: string;
  athlete_id: string;
  sport: string;
  season: string;
  team_label: string;
  competition: string | null;
  matches: number;
  minutes: number;
  score: number;
  assists: number;
  penalty_minor: number;
  penalty_major: number;
  score_per_90: number | null;
  assists_per_90: number | null;
  metrics: SeasonStatMetricValue[];
  created_by: string;
  created_at: string;
  updated_at: string;
}

// Тело POST/PATCH — athlete_id добавляется на вызове create, sport сервис
// берёт из команды игрока сам (не передаётся).
// Тема организации (docs/plan-org-branding.md) — здесь используется только
// лого+название в шапке админки, не цвета (own theming на вебе пока не
// подключено, это отдельная задача).
export interface Branding {
  version: number;
  org_id: string | null;
  org_name: string | null;
  logo_url: string | null;
}

export interface SeasonStatPayload {
  season: string;
  team_label: string;
  competition?: string;
  matches: number;
  minutes: number;
  score: number;
  assists: number;
  penalty_minor: number;
  penalty_major: number;
  values: Record<string, number>;
}

// Медиана команды за сезон (GET /season-stats/teams/{id}/benchmark) — ориентир
// радара паспорта. Пустой metrics: в выборке меньше 3 игроков с min_minutes.
export interface TeamBenchmarkMetric {
  key: string;
  per_90: number | null;
  pct: number | null;
  players: number;
}

export interface TeamBenchmark {
  team_id: string;
  season: string;
  min_minutes: number;
  players: number;
  score_per_90: number | null;
  assists_per_90: number | null;
  metrics: TeamBenchmarkMetric[];
}

// Колокольчик (docs/plan-notifications.md). Текст собирается на клиенте по type.
export type NotificationType =
  | "appointment_booked"
  | "appointment_cancelled"
  | "athlete_injury"
  | "athlete_illness"
  | "athlete_pain"
  | "athlete_risk"
  | "athlete_birthday"
  | "event_created"
  | "event_updated"
  | "event_cancelled"
  | "rpe_reminder"
  | "wellness_reminder"
  | "availability_changed"
  | "team_invitation";

export interface AppNotification {
  id: string;
  type: NotificationType;
  appointment_at?: string | null;
  created_at: string;
  read_at: string | null;
  team_id: string | null;
  athlete: { id: string; name: string } | null;
  event: { id: string | null; type: string; title: string | null; planned_start: string } | null;
  reasons: string[];
  status: AvailabilityStatus | null;
  invitation?: {
    id: string;
    organization_name: string;
    team_names: string[];
    status: "pending" | "accepted" | "declined" | "revoked" | "expired";
  } | null;
}

export interface NotificationPage {
  items: AppNotification[];
  next_cursor: string | null;
}
