import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import type { WellnessHistory } from './wellnessHistory';
import { activeTeamStore } from '../auth/activeTeam';
import { diarySections, type AthleteDiary } from './diary';
import { api, apiBlobUri, patch, post, upload } from './client';
import type {
  AppNotification,
  AthleteProfile,
  Attendance,
  CycleLog,
  CycleSettings,
  CycleStaffView,
  Features,
  FoodItem,
  FoodItemPayload,
  FoodLogPayload,
  NotificationPage,
  NutritionDay,
  NutritionTarget,
  Consent,
  ConsentAudience,
  ConsentList,
  ConsentScope,
  PolicyConsentKind,
  PolicyConsents,
  AttendanceStatus,
  AvailabilitySummary,
  CalendarEvent,
  DailyMetric,
  EventPayload,
  EventUpdatePayload,
  Invitation,
  InvitePayload,
  Me,
  ReadinessBreakdown,
  ReadinessBreakdownAverage,
  RpeEntry,
  RpeSession,
  RpePayload,
  SquadStatus,
  Streak,
  TeamInjuries,
  TeamMember,
  TeamSummary,
  WeightGoal,
  WellnessEntry,
  WellnessPayload,
  Exercise,
  ExerciseBodyPart,
  ExerciseTrainingType,
  ExerciseFacets,
  ExerciseHistory,
  ExercisePage,
  SessionSet,
  Workout,
  WorkoutPayload,
  WorkoutSession,
  WorkoutSessionFinish,
  WorkoutResult,
  WorkoutSessionShort,
  WorkoutShort,
} from './types';
import { daysAgoISO, localDayBounds, todayISO, tzOffsetMin } from './dates';

export { todayISO };

export const useMe = (enabled = true) =>
  useQuery({ queryKey: ['me'], enabled, queryFn: () => api<Me>('/auth/me') });

export const useMyTeams = (enabled = true) =>
  useQuery({
    queryKey: ['teams'],
    enabled,
    queryFn: () => api<{ id: string; org_id: string; name: string; short_name?: string | null }[]>('/teams'),
  });

export const useMetrics = (days = 28) =>
  useQuery({
    queryKey: ['metrics', days],
    queryFn: () =>
      api<DailyMetric[]>(`/analytics/me/metrics?date_from=${daysAgoISO(days - 1)}&date_to=${todayISO()}`),
  });

export const useStreaks = () =>
  useQuery({ queryKey: ['streaks'], queryFn: () => api<Streak[]>('/analytics/me/streaks') });

/** Ряд метрик другого игрока — для отчёта тренера/врача (ensure_can_view_athlete). */
export const useAthleteMetrics = (athleteId: string | undefined, days = 28) =>
  useQuery({
    queryKey: ['athlete-metrics', athleteId, days],
    enabled: !!athleteId,
    queryFn: () =>
      api<DailyMetric[]>(
        `/analytics/athletes/${athleteId}/metrics?date_from=${daysAgoISO(days - 1)}&date_to=${todayISO()}`,
      ),
  });

/** История RPE другого игрока — для детальной карточки за день в отчёте тренера/
 * врача (ensure_can_view_athlete). Не мед. деталь — только exertion/duration/load/
 * performance, тех же полей, что уже видны через LoadBars/ReadinessBreakdownSection. */
export const useAthleteRpeHistory = (athleteId: string | undefined, days = 28) =>
  useQuery({
    queryKey: ['athlete-rpe', athleteId, days],
    enabled: !!athleteId,
    queryFn: () =>
      api<RpeEntry[]>(
        `/rpe/athletes/${athleteId}?date_from=${daysAgoISO(days - 1)}&date_to=${todayISO()}`,
      ),
  });

/** Полный опрос другого игрока за день — экран «День целиком» (athlete/[id]/day/[date].tsx).
 * В отличие от useAthleteRpeHistory выше, это НЕ урезано: карта боли, комментарий,
 * структурные injury/symptom — тренер и врач видят одинаково (ensure_can_view_athlete
 * уже пускает обоих, схема на бэкенде не резалась никогда — резал только этот хук). */
export const useAthleteWellnessHistory = (athleteId: string | undefined, days = 28) =>
  useQuery({
    queryKey: ['athlete-wellness', athleteId, days],
    enabled: !!athleteId,
    queryFn: () =>
      api<WellnessEntry[]>(
        `/wellness/athletes/${athleteId}?date_from=${daysAgoISO(days - 1)}&date_to=${todayISO()}`,
      ),
  });

/** Цикл в отчёте штаба — спецкатегория, доступ по согласию (ensure_can_view_sensitive).
 * Нет согласия → 403, секция просто не рисуется, поэтому retry:false, без тоста с
 * ошибкой. Витрина одна для coach и medic — детализации не осталось скрывать. */
export const useAthleteCycleState = (athleteId: string | undefined) =>
  useQuery({
    queryKey: ['athlete-cycle-state', athleteId],
    enabled: !!athleteId,
    retry: false,
    queryFn: () => api<CycleStaffView>(`/cycle/athletes/${athleteId}/state`),
  });

/** Разбивка Readiness за день — почему именно такой балл (раздел 6.4 ТЗ).
 * athleteId=undefined — свои данные (/me); задан — чужие, по правилам ensure_can_view_athlete.
 * retry:false — 404 «опроса в этот день не было» ожидаемое состояние, не сбой сети. */
export const useReadinessBreakdown = (athleteId: string | undefined, day: string | undefined) =>
  useQuery({
    queryKey: ['readiness-breakdown', athleteId ?? 'me', day],
    enabled: !!day,
    retry: false,
    queryFn: () =>
      api<ReadinessBreakdown>(
        `${athleteId ? `/analytics/athletes/${athleteId}` : '/analytics/me'}/readiness-breakdown?day=${day}`,
      ),
  });

/** Средняя разбивка за период — какой критерий в среднем тянет вниз (7/28 дней). */
export const useReadinessBreakdownAverage = (
  athleteId: string | undefined,
  days: number,
  enabled = true,
) =>
  useQuery({
    queryKey: ['readiness-breakdown-average', athleteId ?? 'me', days],
    enabled,
    queryFn: () =>
      api<ReadinessBreakdownAverage>(
        `${athleteId ? `/analytics/athletes/${athleteId}` : '/analytics/me'}/readiness-breakdown/average` +
          `?date_from=${daysAgoISO(days - 1)}&date_to=${todayISO()}`,
      ),
  });

export const useWellnessHistory = (days = 30) =>
  useQuery({
    queryKey: ['wellness', days],
    queryFn: () =>
      api<WellnessEntry[]>(`/wellness/me?date_from=${daysAgoISO(days - 1)}&date_to=${todayISO()}`),
  });

export const useRpeHistory = (days = 30) =>
  useQuery({
    queryKey: ['rpe', days],
    queryFn: () => api<RpeEntry[]>(`/rpe/me?date_from=${daysAgoISO(days - 1)}&date_to=${todayISO()}`),
  });

/** Сессии дня для карточки RPE: что уже закончилось и что уже оценено. */
export const useRpeSessions = (dayISO: string) =>
  useQuery({
    queryKey: ['rpe-sessions', dayISO],
    // Сутки режет сервер, но по локальному дню игрока — иначе после полуночи
    // в UTC+3 в «сегодня» попадали бы вчерашние тренировки
    queryFn: () => api<RpeSession[]>(`/rpe/sessions?day=${dayISO}&tz_offset_min=${tzOffsetMin()}`),
  });

export const useSquadStatus = (teamId: string | undefined) =>
  useQuery({
    queryKey: ['squad', teamId],
    enabled: !!teamId,
    queryFn: () => api<SquadStatus>(`/dashboard/teams/${teamId}/squad-status`),
  });

export function useSaveDailyComment(teamId: string, athleteId: string, day: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (text: string) => api<void>(`/dashboard/teams/${teamId}/athletes/${athleteId}/comments/${day}`, {
      method: 'PUT', body: JSON.stringify({ text }),
    }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['squad', teamId] }),
  });
}

export const useTeamSummary = (teamId: string | undefined) =>
  useQuery({
    queryKey: ['team-summary', teamId],
    enabled: !!teamId,
    queryFn: () => api<TeamSummary>(`/dashboard/teams/${teamId}/summary`),
  });

export const useTeamInjuries = (teamId: string | undefined) =>
  useQuery({
    queryKey: ['team-injuries', teamId],
    enabled: !!teamId,
    queryFn: () => api<TeamInjuries>(`/dashboard/teams/${teamId}/injuries`),
  });

export const useMyConsents = () =>
  useQuery({ queryKey: ['consents'], queryFn: () => api<ConsentList>('/consents/me') });

export function useSetConsent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { scope: ConsentScope; audience: ConsentAudience }) =>
      api<Consent>('/consents/me', { method: 'PUT', body: JSON.stringify(payload) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['consents'] }),
  });
}

// Гейт согласий при регистрации (ToS + спецкатегория здоровья) — см. docs/plan-onboarding-consent.md.
export const usePolicyConsents = () =>
  useQuery({ queryKey: ['policy-consents'], queryFn: () => api<PolicyConsents>('/consents/policy') });

export function useSetPolicyConsent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { kind: PolicyConsentKind; granted: boolean }) =>
      api<PolicyConsents>('/consents/policy', { method: 'PUT', body: JSON.stringify(payload) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['policy-consents'] }),
  });
}

export const useMyProfile = () =>
  useQuery({ queryKey: ['profile'], queryFn: () => api<AthleteProfile>('/users/me/profile') });

/** Профиль другого игрока — отчёт тренера/врача (вес/ИМТ, docs/plan-weight-tracking.md).
 * height_cm/weight_kg/bmi доступны штабу команды; admin-only получает null. */
export const useAthleteProfile = (athleteId: string | undefined) =>
  useQuery({
    queryKey: ['athlete-profile', athleteId],
    enabled: !!athleteId,
    queryFn: () => api<AthleteProfile>(`/users/athletes/${athleteId}/profile`),
  });

export function useUpsertProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<Omit<AthleteProfile, 'user_id'>>) =>
      api<AthleteProfile>('/users/me/profile', { method: 'PUT', body: JSON.stringify(body) }),
    onSuccess: (data) => {
      qc.setQueryData(['profile'], data);
      // sex влияет на видимость раздела «Цикл» в профиле — он читает useMe/useMyProfile
      void qc.invalidateQueries({ queryKey: ['profile'] });
    },
  });
}

export const useMyWeightGoal = () =>
  useQuery({
    queryKey: ['weight-goal'],
    queryFn: () => api<WeightGoal | null>('/users/me/weight-goal'),
  });

export function useSetWeightGoal() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (target_weight_kg: number) =>
      api<WeightGoal>('/users/me/weight-goal', {
        method: 'PUT',
        body: JSON.stringify({ target_weight_kg }),
      }),
    onSuccess: (data) => qc.setQueryData(['weight-goal'], data),
  });
}

/** Цель другого игрока — отчёт тренера/врача, только чтение (PUT нет: ставит
 * и меняет цель только сам игрок). null — цели нет или смотрящий не входит
 * в штаб команды (docs/plan-weight-tracking.md). */
export const useAthleteWeightGoal = (athleteId: string | undefined) =>
  useQuery({
    queryKey: ['athlete-weight-goal', athleteId],
    enabled: !!athleteId,
    queryFn: () => api<WeightGoal | null>(`/users/athletes/${athleteId}/weight-goal`),
  });

export function useUploadAvatar() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (form: FormData) => upload<Me>('/users/me/avatar', form),
    onSuccess: (me) => qc.setQueryData(['me'], me),
  });
}

// avatar_url приходит с префиксом /api/v1 — rawRequest его добавляет сам.
// Ключ включает сам url: он меняется при каждой перезагрузке фото → авто-refetch.
export const useAvatar = (avatarUrl: string | null | undefined) =>
  useQuery({
    queryKey: ['avatar', avatarUrl],
    enabled: !!avatarUrl,
    staleTime: 5 * 60_000,
    queryFn: () => apiBlobUri(avatarUrl!.replace(/^\/api\/v1/, '')),
  });

export function useDeleteAvatar() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<void>('/users/me/avatar', { method: 'DELETE' }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['me'] }),
  });
}

export const useCycleSettings = (enabled = true) =>
  useQuery({
    queryKey: ['cycle-settings'],
    enabled,
    queryFn: () => api<CycleSettings>('/cycle/me/settings'),
  });

export function useUpdateCycleSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<CycleSettings>) =>
      api<CycleSettings>('/cycle/me/settings', { method: 'PUT', body: JSON.stringify(body) }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['cycle-settings'] }),
  });
}

export const useCycleLogs = (days = 90, enabled = true) =>
  useQuery({
    queryKey: ['cycle-logs', days],
    enabled,
    queryFn: () =>
      api<CycleLog[]>(`/cycle/me/logs?date_from=${daysAgoISO(days - 1)}&date_to=${todayISO()}`),
  });

/** Гейтить по активной сессии обязательно: эндпоинт требует токена, а закэшенная
 *  ошибка 401 до логина оставила бы фича-вкладки скрытыми после входа. */
export const useFeatures = (enabled = true) =>
  useQuery({ queryKey: ['features'], enabled, queryFn: () => api<Features>('/features') });

export const useNutritionDay = (day: string) =>
  useQuery({
    queryKey: ['nutrition-day', day],
    queryFn: () => api<NutritionDay>(`/nutrition/me/day?day=${day}`),
  });

export const useFoodSearch = (query: string) =>
  useQuery({
    queryKey: ['food-search', query],
    enabled: query.trim().length >= 2,
    queryFn: () => api<FoodItem[]>(`/nutrition/foods/search?q=${encodeURIComponent(query.trim())}`),
  });

export const useRecentFoods = () =>
  useQuery({ queryKey: ['food-recent'], queryFn: () => api<FoodItem[]>('/nutrition/foods/recent') });

export function useLookupBarcode() {
  return useMutation({
    mutationFn: (barcode: string) => api<FoodItem>(`/nutrition/foods/barcode/${barcode}`),
  });
}

function useInvalidateNutrition() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ['nutrition-day'] });
    void qc.invalidateQueries({ queryKey: ['food-recent'] });
  };
}

export function useCreateFood() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: FoodItemPayload) => post<FoodItem>('/nutrition/foods', body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['food-search'] }),
  });
}

export function useAddFoodEntry() {
  const invalidate = useInvalidateNutrition();
  return useMutation({
    mutationFn: (payload: FoodLogPayload) => post<unknown>('/nutrition/me/entries', payload),
    onSuccess: invalidate,
  });
}

export function useDeleteFoodEntry() {
  const invalidate = useInvalidateNutrition();
  return useMutation({
    mutationFn: (entryId: string) => api<void>(`/nutrition/me/entries/${entryId}`, { method: 'DELETE' }),
    onSuccess: invalidate,
  });
}

export function useCopyMeal() {
  const invalidate = useInvalidateNutrition();
  return useMutation({
    mutationFn: (p: { source_day: string; target_day: string; meal: string }) =>
      api<{ copied: number }>(
        `/nutrition/me/copy-meal?source_day=${p.source_day}&target_day=${p.target_day}&meal=${p.meal}`,
        { method: 'POST' },
      ),
    onSuccess: invalidate,
  });
}

export function useSetNutritionTarget() {
  const invalidate = useInvalidateNutrition();
  return useMutation({
    mutationFn: (body: { kcal: number }) =>
      api<NutritionTarget>('/nutrition/me/target', { method: 'PUT', body: JSON.stringify(body) }),
    onSuccess: invalidate,
  });
}

export function useCreateInvite() {
  return useMutation({
    mutationFn: (payload: InvitePayload) => post<Invitation>('/organizations/invites', payload),
  });
}

export const useTeamMembers = (teamId: string | null | undefined) =>
  useQuery({
    queryKey: ['members', teamId],
    enabled: !!teamId,
    queryFn: () => api<TeamMember[]>(`/teams/${teamId}/members`),
  });

/**
 * События за окно дат (границы — UTC-сутки). Без teamId — «мои события» по
 * ВСЕМ командам пользователя сразу + личные (игрок, личный режим: команда
 * одна или нет вовсе, разницы не видно). С teamId — скоуп на одну команду
 * (мультикомандный тренер/медик, переключение активной командой в шапке).
 */
export const useMyEvents = (fromISO: string, toISO: string, teamId?: string | null) =>
  useQuery({
    queryKey: ['events', teamId ?? 'me', fromISO, toISO],
    queryFn: () => {
      // fromISO/toISO — локальные даты, эндпоинт фильтрует по моменту времени
      const { from, to } = localDayBounds(fromISO, toISO);
      const path = teamId ? `/events/teams/${teamId}` : '/events/me';
      return api<CalendarEvent[]>(`${path}?date_from=${from}&date_to=${to}`);
    },
  });

export function useCreateEvent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: EventPayload) => post<CalendarEvent>('/events', payload),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['events'] }),
  });
}

export function useUpdateEvent(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: EventUpdatePayload) => patch<CalendarEvent>(`/events/${eventId}`, payload),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['events'] }),
  });
}

export function useDeleteEvent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (eventId: string) => api<void>(`/events/${eventId}`, { method: 'DELETE' }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['events'] }),
  });
}

/** Посещаемость видит только штаб — включать по роли. */
export const useAttendance = (eventId: string, enabled: boolean) =>
  useQuery({
    queryKey: ['attendance', eventId],
    enabled,
    queryFn: () => api<Attendance[]>(`/events/${eventId}/attendance`),
  });

export function useSetAttendance(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { user_id: string; status: AttendanceStatus }) =>
      api<Attendance>(`/events/${eventId}/attendance`, { method: 'PUT', body: JSON.stringify(body) }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['attendance', eventId] }),
  });
}

export const useAvailabilitySummary = (athleteId: string | undefined) =>
  useQuery({
    queryKey: ['availability', athleteId],
    enabled: !!athleteId,
    queryFn: () => api<AvailabilitySummary>(`/availability/athletes/${athleteId}/summary`),
  });

/**
 * После любой записи данные пересчитываются на сервере — сбрасываем всё связанное.
 * Пересчёт DailyMetric идёт фоновой очередью (Celery), поэтому «свежие» метрики
 * приезжают через секунду-две — делаем отложенную повторную инвалидацию.
 */
function useInvalidateAthleteData() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ['metrics'] });
    void qc.invalidateQueries({ queryKey: ['streaks'] });
    void qc.invalidateQueries({ queryKey: ['wellness'] });
    void qc.invalidateQueries({ queryKey: ['rpe'] });
    void qc.invalidateQueries({ queryKey: ['rpe-sessions'] });
    setTimeout(() => {
      void qc.invalidateQueries({ queryKey: ['metrics'] });
      void qc.invalidateQueries({ queryKey: ['streaks'] });
    }, 3000);
  };
}

export function useSubmitWellness() {
  const invalidate = useInvalidateAthleteData();
  return useMutation({
    mutationFn: (payload: WellnessPayload) => post('/wellness', payload),
    onSuccess: invalidate,
  });
}

export function useSubmitRpe() {
  const invalidate = useInvalidateAthleteData();
  return useMutation({
    mutationFn: (payload: RpePayload) => post('/rpe', payload),
    onSuccess: invalidate,
  });
}

export function useUpdateMe() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      last_name?: string;
      first_name?: string;
      middle_name?: string;
      locale?: string;
    }) => patch<Me>('/users/me', body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['me'] }),
  });
}

// ------------------------------------------------------------------ колокольчик

/** Счётчик непрочитанных: раз в минуту; возврат в приложение ловит NotificationBell. */
export const useUnreadCount = (enabled = true) =>
  useQuery({
    queryKey: ['notifications', 'unread'],
    enabled,
    queryFn: () => api<{ count: number }>('/notifications/unread-count?appointments=true'),
    refetchInterval: 60_000,
    staleTime: 15_000,
  });

export const useNotifications = () =>
  useInfiniteQuery({
    queryKey: ['notifications', 'feed'],
    refetchInterval: 30_000,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      api<NotificationPage>(
        `/notifications?appointments=true&limit=30${pageParam ? `&cursor=${encodeURIComponent(pageParam)}` : ''}`,
      ),
    getNextPageParam: (last) => last.next_cursor,
  });

export function useMarkNotificationRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (n: AppNotification) => post<void>(`/notifications/${n.id}/read?appointments=true`, {}),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['notifications'] }),
  });
}

export function useMarkAllNotificationsRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => post<void>('/notifications/read-all?appointments=true', {}),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['notifications'] }),
  });
}

// ---------------------------------------------------------------- тренировки
// docs/plan-workout-builder.md. Справочник бесплатный и открыт всегда;
// шаблоны и выполнение гейтятся features.workouts на экранах.

const EXERCISE_PAGE = 50;

export interface ExerciseFilter {
  query: string;
  trainingType?: ExerciseTrainingType | null;
  bodyPart: ExerciseBodyPart | null;
  equipment: string | null;
  lang: string;
}

export const useExerciseSearch = (filter: ExerciseFilter) =>
  useInfiniteQuery({
    queryKey: ['exercises', filter],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams({
        lang: filter.lang,
        limit: String(EXERCISE_PAGE),
        offset: String(pageParam),
      });
      const q = filter.query.trim();
      if (q.length >= 2) params.set('q', q);
      if (filter.trainingType) params.set('training_type', filter.trainingType);
      if (filter.bodyPart) params.set('body_part', filter.bodyPart);
      if (filter.equipment) params.set('equipment', filter.equipment);
      return api<ExercisePage>(`/exercises?${params.toString()}`);
    },
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, page) => n + page.items.length, 0);
      return loaded < last.total ? loaded : undefined;
    },
    // Справочник меняется только реимпортом
    staleTime: 60 * 60_000,
  });

export const useExerciseFacets = () =>
  useQuery({
    queryKey: ['exercise-facets'],
    staleTime: 60 * 60_000,
    queryFn: () => api<ExerciseFacets>('/exercises/facets'),
  });

export const useExercise = (id: string | undefined) =>
  useQuery({
    queryKey: ['exercise', id],
    enabled: !!id,
    staleTime: 60 * 60_000,
    queryFn: () => api<Exercise>(`/exercises/${id}`),
  });

/** Картинка/GIF под токеном → data-URI, как аватар. Контент не меняется, кэш вечный. */
export const useExerciseMedia = (id: string, kind: 'image' | 'gif', enabled: boolean) =>
  useQuery({
    queryKey: ['exercise-media', id, kind],
    enabled,
    staleTime: Infinity,
    gcTime: 30 * 60_000,
    queryFn: () => apiBlobUri(`/exercises/${id}/${kind}`),
  });

export const useExerciseHistory = (id: string | undefined, enabled: boolean) =>
  useQuery({
    queryKey: ['exercise-history', id],
    enabled: !!id && enabled,
    queryFn: () => api<ExerciseHistory[]>(`/exercises/${id}/history`),
  });

export const useMyWorkouts = (enabled = true) =>
  useQuery({ queryKey: ['workouts'], enabled, queryFn: () => api<WorkoutShort[]>('/workouts/me') });

export const useWorkout = (id: string | undefined) =>
  useQuery({
    queryKey: ['workout', id],
    enabled: !!id,
    queryFn: () => api<Workout>(`/workouts/${id}`),
  });

function useInvalidateWorkouts() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ['workouts'] });
    void qc.invalidateQueries({ queryKey: ['workout'] });
    // Название шаблона показывается в календаре
    void qc.invalidateQueries({ queryKey: ['events'] });
  };
}

export function useCreateWorkout() {
  const invalidate = useInvalidateWorkouts();
  return useMutation({
    mutationFn: (body: WorkoutPayload) => post<Workout>('/workouts', body),
    onSuccess: invalidate,
  });
}

export function useReplaceWorkout(id: string) {
  const invalidate = useInvalidateWorkouts();
  return useMutation({
    mutationFn: (body: WorkoutPayload) =>
      api<Workout>(`/workouts/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
    onSuccess: invalidate,
  });
}

export function useDeleteWorkout() {
  const invalidate = useInvalidateWorkouts();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/workouts/${id}`, { method: 'DELETE' }),
    onSuccess: invalidate,
  });
}

// Выполнение

export const useActiveSession = (enabled = true) =>
  useQuery({
    queryKey: ['workout-session', 'active'],
    enabled,
    // 204 → undefined; react-query не хранит undefined, поэтому null
    queryFn: async () => (await api<WorkoutSession | undefined>('/workout-sessions/active')) ?? null,
  });

/** Экран выполнения строит черновик из этих данных, поэтому при каждом открытии
 *  перезапрашиваем: кэш мог остаться от прошлого открытия без последних правок. */
export const useWorkoutSession = (id: string | undefined) =>
  useQuery({
    queryKey: ['workout-session', id],
    enabled: !!id,
    refetchOnMount: 'always',
    queryFn: () => api<WorkoutSession>(`/workout-sessions/${id}`),
  });

/** Кто из игроков выполнил упражнения командного события: только штабу команды. */
export const useWorkoutResults = (eventId: string | undefined, enabled = true) =>
  useQuery({
    queryKey: ['workout-sessions', 'results', eventId],
    enabled: enabled && !!eventId,
    queryFn: () => api<WorkoutResult[]>(`/events/${eventId}/workout-results`),
  });

/** Сессия конкретного события, без окна дат: событие может стоять на любой день. */
export const useEventWorkoutSession = (eventId: string | undefined, enabled = true) =>
  useQuery({
    queryKey: ['workout-sessions', 'event', eventId],
    enabled: enabled && !!eventId,
    queryFn: async () =>
      (await api<WorkoutSessionShort[]>(`/workout-sessions/me?event_id=${eventId}`))[0] ?? null,
  });

function useInvalidateSessions() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ['workout-session'] });
    void qc.invalidateQueries({ queryKey: ['workout-sessions'] });
    void qc.invalidateQueries({ queryKey: ['exercise-history'] });
    void qc.invalidateQueries({ queryKey: ['events'] });
    // Завершённая тренировка сразу открывает RPE для события (rpe_service)
    void qc.invalidateQueries({ queryKey: ['rpe-sessions'] });
  };
}

export type StartSessionPayload = { event_id: string } | { workout_id: string; date: string };

export function useStartSession() {
  const invalidate = useInvalidateSessions();
  return useMutation({
    mutationFn: (body: StartSessionPayload) => post<WorkoutSession>('/workout-sessions', body),
    onSuccess: invalidate,
  });
}

/** Сохранение подходов по ходу тренировки. Кэш сессии обновляем ответом, без
 *  инвалидации: экран держит свой черновик, и перезапрос не должен его сбивать. */
export function useSaveSessionSets(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (sets: SessionSet[]) =>
      api<WorkoutSession>(`/workout-sessions/${id}/sets`, { method: 'PUT', body: JSON.stringify({ sets }) }),
    onSuccess: (session) => qc.setQueryData(['workout-session', id], session),
  });
}

export function useFinishSession(id: string) {
  const invalidate = useInvalidateSessions();
  return useMutation({
    mutationFn: () => post<WorkoutSessionFinish>(`/workout-sessions/${id}/finish`, {}),
    onSuccess: invalidate,
  });
}

export function useDiscardSession() {
  const invalidate = useInvalidateSessions();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/workout-sessions/${id}`, { method: 'DELETE' }),
    onSuccess: invalidate,
  });
}


export function useDiaryAccess() {
  const me = useMe();
  const features = useFeatures();
  const teams = useMyTeams();
  const activeTeamId = activeTeamStore((s) => s.activeTeamId);
  const team = teams.data?.length === 1
    ? teams.data[0]
    : teams.data?.find((item) => item.id === activeTeamId);
  return { teamId: team?.id, sections: diarySections(me.data, team, features.data) };
}

export const useAthleteDiary = (teamId: string, athleteId: string, end: string, enabled: boolean) =>
  useQuery({
    enabled,
    queryKey: ['athlete-diary', teamId, athleteId, end],
    queryFn: () => api<AthleteDiary>(`/teams/${teamId}/athletes/${athleteId}/diary?end=${end}`),
    gcTime: 0,
    staleTime: 0,
  });

export const useTeamWellnessHistory = (
  teamId: string, athleteId: string, period: {from: string; to: string} | null, enabled: boolean,
) => useQuery({
  enabled,
  queryKey: ['wellness-history', teamId, athleteId, period],
  // Оставляем график смонтированным при смене периода только для того же игрока и команды.
  placeholderData: (previous, query) =>
    query?.queryKey[1] === teamId && query.queryKey[2] === athleteId ? previous : undefined,
  queryFn: () => api<WellnessHistory>(
    `/analytics/athletes/${athleteId}/wellness-history?team_id=${teamId}` +
    (period ? `&date_from=${period.from}&date_to=${period.to}` : ''),
  ),
  gcTime: 0,
  staleTime: 0,
});
