// Календарь (ТЗ 3.5): командное расписание + индивидуальные события.
// Месячная сетка с точками по типам, агенда выбранного дня, создание по «+».

import { useRouter } from 'expo-router';
import { useMemo, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { useCycleLogs, useFeatures, useMe, useMyEvents, useMyProfile, useMyTeams } from '@/api/hooks';
import { useAppointmentAccess, useVisits, type Visit } from '@/api/appointments';
import { clubDay, visitDate, visitTime } from '@/api/appointmentDates';
import type { CalendarEvent } from '@/api/types';
import { activeTeamStore } from '@/auth/activeTeam';
import { TeamBadge } from '@/components/TeamBadge';
import { PlusIcon } from '@/components/Icons';
import { toLocalISO } from '@/api/dates';
import { MonthCalendar } from '@/components/MonthCalendar';
import { Screen } from '@/components/Screen';
import { ScreenTitle } from '@/components/Typography';
import { eventTypeColor, spacing, type Theme, useStyles, useTheme } from '@/theme';

function timeLabel(iso: string, locale: string): string {
  return new Date(iso).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
}

export default function Calendar() {
  const th = useTheme();
  const styles = useStyles(makeStyles);
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const [month, setMonth] = useState(() => new Date());
  const [selected, setSelected] = useState(() => toLocalISO(new Date()));

  // Окно месяца ± день — чтобы таймзона не съедала события на границах
  const { fromISO, toISO } = useMemo(() => {
    const first = new Date(month.getFullYear(), month.getMonth(), 1);
    const last = new Date(month.getFullYear(), month.getMonth() + 1, 0);
    first.setDate(first.getDate() - 1);
    last.setDate(last.getDate() + 1);
    return { fromISO: toLocalISO(first), toISO: toLocalISO(last) };
  }, [month]);

  // Личный режим/игрок — как раньше, «мои события» без привязки к команде
  // (у игрока она одна, у человека без организации — нет вовсе). Скоуп на
  // активную команду нужен только мультикомандному тренеру/медику, иначе
  // переключение команды в шапке никак не влияло на список событий.
  const me = useMe();
  const isStaff = me.data != null && me.data.global_role !== 'player' && me.data.org_id != null;
  const teams = useMyTeams(isStaff);
  const storedTeamId = activeTeamStore((s) => s.activeTeamId);
  const activeTeamId = isStaff ? storedTeamId ?? teams.data?.[0]?.id ?? null : null;

  const events = useMyEvents(fromISO, toISO, activeTeamId);

  // Дни месячных — неяркая красная подложка, см. MonthCalendar.periodDays.
  // Гейт по фиче+полу: нет смысла дёргать /cycle/me/logs для всех подряд, а
  // трекинг всегда доступен игроку-женщине, отдельного «включить» нет
  // (решение 2026-10-17).
  const features = useFeatures();
  const access = useAppointmentAccess();
  const visits = useVisits(fromISO, toISO);
  const schedule = access.athlete && !visits.isError ? visits.data : undefined;
  const zone = schedule?.timezone ?? 'UTC';
  const nearest = schedule?.next_visit;
  const profile = useMyProfile();
  const cycleEnabled = features.data?.cycle === true && profile.data?.sex === 'female';
  const cycleLogs = useCycleLogs(90, cycleEnabled);
  const periodDays = useMemo(() => {
    const set = new Set<string>();
    for (const log of cycleLogs.data ?? []) if (log.on_period) set.add(log.date);
    return set;
  }, [cycleLogs.data]);

  const { marks, byDay } = useMemo(() => {
    const dayMarks: Record<string, string[]> = {};
    const grouped: Record<string, CalendarEvent[]> = {};
    for (const event of events.data ?? []) {
      const day = toLocalISO(new Date(event.planned_start));
      (grouped[day] ??= []).push(event);
      (dayMarks[day] ??= []).push(eventTypeColor(event.type, th));
    }
    for (const visit of schedule?.items ?? []) {
      const day = toLocalISO(new Date(visit.starts_at));
      (dayMarks[day] ??= []).push(eventTypeColor('appointment', th));
    }
    return { marks: dayMarks, byDay: grouped };
  }, [events.data, schedule, th]);

  const dayEvents = [
    ...(byDay[selected] ?? []),
    ...(schedule?.items ?? []).filter((item) => toLocalISO(new Date(item.starts_at)) === selected),
  ].sort((a, b) => Date.parse('booking_id' in a ? a.starts_at : a.planned_start)
    - Date.parse('booking_id' in b ? b.starts_at : b.planned_start));

  const openVisit = (item: Visit) => router.push({
    pathname: '/appointments',
    params: { date: clubDay(item.starts_at, zone), booking: item.booking_id },
  });

  const changeMonth = (delta: 1 | -1) => {
    setMonth((prev) => new Date(prev.getFullYear(), prev.getMonth() + delta, 1));
  };

  const openEvent = (event: CalendarEvent) => {
    router.push({
      pathname: '/event/[id]',
      params: {
        id: event.id,
        type: event.type,
        title: event.title ?? '',
        start: event.planned_start,
        duration: String(event.planned_duration_min),
        teamId: event.team_id ?? '',
        createdBy: event.created_by,
        workoutId: event.workout_id ?? '',
        // Кому назначены упражнения командного события, через запятую; пусто = всем
        workoutAthletes: (event.workout_athlete_ids ?? []).join(','),
      },
    });
  };

  const selectedLabel = new Date(`${selected}T12:00:00`)
    .toLocaleDateString(i18n.language, { weekday: 'long', day: 'numeric', month: 'long' })
    .toUpperCase();

  return (
    <Screen>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.header}>
          <ScreenTitle>{t('calendar.title')}</ScreenTitle>
          <TeamBadge />
        </View>

        <MonthCalendar
          month={month}
          selected={selected}
          marks={marks}
          periodDays={periodDays}
          onSelectDay={setSelected}
          onChangeMonth={changeMonth}
        />

        {access.athlete && (visits.isError || nearest) && (
          <View style={[styles.list, { marginTop: spacing.m }]}>
            {visits.isError && (
              <Pressable style={styles.row} onPress={() => void visits.refetch()}>
                <Text style={styles.rowMeta}>{t('appointments.error')} · {t('common.retry')}</Text>
              </Pressable>
            )}
            {nearest && (
              <Pressable accessibilityRole="button" style={styles.row} onPress={() => openVisit(nearest)}>
                <View style={[styles.typeBar, styles.appointmentBar]} />
                <View style={styles.rowMain}>
                  <Text style={styles.rowMeta}>{t('appointments.next')} · {zone}</Text>
                  <Text style={styles.rowTitle}>{nearest.specialist.name || t('appointments.staff')}</Text>
                </View>
                <View style={styles.rowSide}>
                  <Text style={styles.rowTime}>{visitTime(nearest.starts_at, zone, i18n.language)}</Text>
                  <Text style={styles.rowMeta}>{visitDate(nearest.starts_at, zone, i18n.language)}</Text>
                </View>
              </Pressable>
            )}
          </View>
        )}
        <Text style={styles.dayLabel}>{selectedLabel}</Text>

        {dayEvents.length > 0 ? (
          <View style={styles.list}>
            {dayEvents.map((event, i) => 'booking_id' in event ? (
              <Pressable key={event.booking_id} accessibilityRole="button" onPress={() => openVisit(event)} style={styles.row}>
                <View style={[styles.typeBar, styles.appointmentBar]} />
                <View style={styles.rowMain}>
                  <Text style={styles.rowTitle}>{event.specialist.name || t('appointments.staff')}</Text>
                  <Text style={styles.rowMeta}>{event.location}</Text>
                </View>
                <View style={styles.rowSide}>
                  <Text style={styles.rowTime}>{timeLabel(event.starts_at, i18n.language)}</Text>
                  <Text style={styles.rowMeta}>{timeLabel(event.ends_at, i18n.language)}</Text>
                </View>
              </Pressable>
            ) : (
              <Pressable
                key={event.id}
                accessibilityRole="button"
                onPress={() => openEvent(event)}
                style={[styles.row, i === dayEvents.length - 1 && { borderBottomWidth: 0 }]}
              >
                <View style={[styles.typeBar, { backgroundColor: eventTypeColor(event.type, th) }]} />
                <View style={styles.rowMain}>
                  <Text style={styles.rowTitle} numberOfLines={1}>
                    {event.title || t(`calendar.types.${event.type}`)}
                  </Text>
                  <Text style={styles.rowMeta}>
                    {t(`calendar.types.${event.type}`)}
                    {event.team_id ? '' : ` · ${t('calendar.personal')}`}
                    {/* Имя списка упражнений: имя шаблона, из которого брали; повтор заголовка не пишем */}
                    {event.workout_name &&
                    event.workout_name !== (event.title || t(`calendar.types.${event.type}`))
                      ? ` · ${event.workout_name}`
                      : ''}
                  </Text>
                </View>
                <View style={styles.rowSide}>
                  <Text style={styles.rowTime}>{timeLabel(event.planned_start, i18n.language)}</Text>
                  <Text style={styles.rowDuration}>
                    {t('calendar.durationMin', { min: event.planned_duration_min })}
                  </Text>
                </View>
              </Pressable>
            ))}
          </View>
        ) : (
          <Text style={styles.empty}>{t('calendar.empty')}</Text>
        )}
      </ScrollView>

      <Pressable
        accessibilityRole="button"
        accessibilityLabel={t('calendar.create')}
        onPress={() => router.push({ pathname: '/event-create', params: { date: selected } })}
        style={({ pressed }) => [styles.fab, pressed && { opacity: 0.85 }]}
      >
        <PlusIcon color={th.onBrand} />
      </Pressable>
    </Screen>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: spacing.l,
  },
  content: { padding: spacing.screen, paddingBottom: 120 },
  dayLabel: {
    fontFamily: th.font.semibold,
    fontSize: 11,
    color: th.textMuted,
    letterSpacing: 1.4,
    marginTop: spacing.xl,
    marginBottom: spacing.m,
  },
  list: {
    backgroundColor: th.surface,
    borderWidth: 1,
    borderColor: th.border,
    borderRadius: th.radius.card,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.m,
    paddingHorizontal: spacing.l,
    paddingVertical: spacing.m,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: th.border,
  },
  typeBar: { width: 4, height: 36, borderRadius: 2 },
  appointmentBar: { backgroundColor: eventTypeColor('appointment', th) },
  rowMain: { flex: 1, gap: 2 },
  rowTitle: { fontFamily: th.font.semibold, fontSize: 15, color: th.text },
  rowMeta: { fontFamily: th.font.regular, fontSize: 12, color: th.textMuted },
  rowSide: { alignItems: 'flex-end', gap: 2 },
  rowTime: { fontFamily: th.font.semibold, fontSize: 15, color: th.text, fontVariant: ['tabular-nums'] },
  rowDuration: { fontFamily: th.font.regular, fontSize: 12, color: th.textMuted },
  empty: {
    fontFamily: th.font.regular,
    fontSize: 14,
    color: th.textMuted,
    textAlign: 'center',
    paddingVertical: spacing.xxl,
  },
  fab: {
    position: 'absolute',
    right: spacing.screen,
    bottom: spacing.xl,
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: th.brand,
    alignItems: 'center',
    justifyContent: 'center',
    shadowColor: th.brand,
    shadowOpacity: 0.45,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 4 },
    elevation: 8,
  },
});
