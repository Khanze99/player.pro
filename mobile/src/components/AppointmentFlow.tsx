import { useRouter } from 'expo-router';
import { type ReactNode, useState } from 'react';
import { Image, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';
import {
  type FreeSlot,
  type Role,
  type Specialist,
  type Visit,
  useAppointmentAccess,
  useAppointmentAction,
  useOptions,
  useSpecialists,
  useVisits,
} from '@/api/appointments';
import { visitDate, visitTime } from '@/api/appointmentDates';
import { ApiError, NetworkError } from '@/api/client';
import { useAvatar } from '@/api/hooks';
import { confirmAction } from '@/components/confirm';
import { Button } from '@/components/Button';
import { ChevronIcon } from '@/components/Icons';
import { MicroLabel } from '@/components/Typography';
import { Screen } from '@/components/Screen';
import { spacing, status, type Theme, useStyles, useTheme } from '@/theme';

const roles: Role[] = ['medic', 'masseur', 'rehab_specialist', 'fitness_coach', 'coach', 'head_coach'];

// Спокойные оттенки для инициалов. Фотографии команды оставляем без обработки.
const roleInk: Record<Role, string> = {
  medic: '#74D1C2',
  rehab_specialist: '#94B8EB',
  masseur: '#B9A6E5',
  fitness_coach: '#E1B781',
  coach: '#98BCE0',
  head_coach: '#98BCE0',
};

function Person({ person }: { person: Omit<Specialist, 'next_at'> }) {
  const styles = useStyles(makeStyles);
  const { t } = useTranslation();
  const avatar = useAvatar(person.avatar_url);
  const role = person.roles.map((item) => t(`appointments.roles.${item}`)).join(' · ');
  const name = person.name.trim();
  const ink = roleInk[person.roles[0]] ?? '#98BCE0';
  const initials = (name || role)
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase();
  return (
    <View style={styles.person}>
      {avatar.data ? (
        <Image source={{ uri: avatar.data }} style={styles.photo} />
      ) : (
        <View style={[styles.photo, { backgroundColor: ink + '1B', borderColor: ink + '40' }]}>
          <Text style={[styles.initials, { color: ink }]}>{initials}</Text>
        </View>
      )}
      <View style={styles.identity}>
        <Text style={styles.name}>{name || role || t('appointments.staff')}</Text>
        {!!name && <Text style={styles.role}>{role}</Text>}
      </View>
    </View>
  );
}

type Props = { sourceDay: string } & (
  { booking: string; pickerHeader?: never } | { booking?: never; pickerHeader: ReactNode }
);

export function AppointmentFlow({ sourceDay, booking, pickerHeader }: Props) {
  const router = useRouter();
  const { t, i18n } = useTranslation();
  const th = useTheme();
  const styles = useStyles(makeStyles);
  const access = useAppointmentAccess();
  const [role, setRole] = useState<Role | ''>('');
  const [person, setPerson] = useState<Specialist>();
  const [slot, setSlot] = useState<FreeSlot>();
  const [result, setResult] = useState<Visit | null>();
  const [notice, setNotice] = useState('');
  const mine = useVisits(sourceDay, sourceDay);
  const directory = useSpecialists(sourceDay, role, !person && !booking);
  const options = useOptions(person?.id, sourceDay, role);
  const mutation = useAppointmentAction();
  const list = Array.from(
    new Map(
      directory.data?.pages.flatMap((page) => page.items.map((item) => [item.id, item] as const)),
    ).values(),
  );
  const visit = access.athlete ? mine.data?.items.find((i) => i.booking_id === booking) : undefined;
  const zone = options.data?.timezone ?? directory.data?.pages[0]?.timezone ?? mine.data?.timezone ?? 'UTC';
  const fmt = (iso: string) => visitTime(iso, zone, i18n.language);
  const dateLabel = (iso: string) => visitDate(iso, zone, i18n.language);
  const close = () => (router.canGoBack() ? router.back() : router.replace('/(tabs)/calendar'));
  function back() {
    if (mutation.isPending) return;
    setNotice('');
    if (result !== undefined || booking) close();
    else if (slot) setSlot(undefined);
    else if (person) {
      setPerson(undefined);
      void directory.refetch();
    } else close();
  }
  function action(label: string, onPress: () => void, active = false, key = label) {
    return (
      <Pressable
        key={key}
        accessibilityRole="button"
        accessibilityState={{ selected: active }}
        onPress={onPress}
        style={[styles.chip, active && styles.active]}
      >
        <Text style={active ? styles.link : styles.main}>{label}</Text>
      </Pressable>
    );
  }
  function failure(retry: () => unknown) {
    return (
      <View style={styles.card}>
        <Text style={styles.sub}>{t('appointments.error')}</Text>
        {action(t('common.retry'), () => void retry())}
      </View>
    );
  }
  function submit() {
    if (mutation.isPending || (!slot && !visit)) return;
    setNotice('');
    mutation.mutate(slot ? { kind: 'book', slot } : { kind: 'cancel', visit: visit! }, {
      onSuccess: (data) => setResult(data?.cancelled ? null : data),
      onError: (error) => {
        if (error instanceof ApiError && error.status === 409) {
          setNotice(t(error.detail === 'overlap' ? 'appointments.overlap' : 'appointments.conflict'));
          setSlot(undefined);
        } else
          setNotice(t(error instanceof NetworkError ? 'appointments.uncertain' : 'appointments.unavailable'));
      },
    });
  }
  function summary(item: FreeSlot | Visit, who: Omit<Specialist, 'next_at'>) {
    return (
      <View style={styles.card}>
        <Person person={who} />
        <Text style={styles.heading}>
          {dateLabel(item.starts_at)} · {fmt(item.starts_at)}–{fmt(item.ends_at)}
        </Text>
        <Text style={styles.main}>{item.location}</Text>
        <Text style={styles.sub}>{zone}</Text>
        {'event_conflict' in item && item.event_conflict && (
          <Text style={styles.warning}>{t('appointments.warning')}</Text>
        )}
      </View>
    );
  }
  function content() {
    if (result !== undefined)
      return (
        <>
          <Text style={styles.heading}>{t(result ? 'appointments.success' : 'appointments.cancelled')}</Text>
          {result && summary(result, result.specialist)}
          <Button title={t('appointments.calendar')} onPress={close} />
        </>
      );
    if (booking) {
      if (mine.isLoading) return <Text style={styles.sub}>{t('appointments.loading')}</Text>;
      if (mine.isError) return failure(mine.refetch);
      if (!visit) return <Text style={styles.sub}>{t('appointments.unavailable')}</Text>;
      return (
        <>
          {summary(visit, visit.specialist)}
          {visit.can_cancel && (
            <>
              <Button title={t('appointments.calendar')} onPress={close} disabled={mutation.isPending} />
              <Pressable
                accessibilityRole="button"
                disabled={mutation.isPending}
                onPress={() =>
                  confirmAction({
                    title: t('appointments.cancel'),
                    message: t('appointments.cancelTitle'),
                    confirmLabel: t('appointments.cancel'),
                    cancelLabel: t('appointments.keep'),
                    destructive: true,
                    onConfirm: submit,
                  })
                }
                style={styles.chip}
              >
                <Text style={styles.warning}>{t('appointments.cancel')}</Text>
              </Pressable>
            </>
          )}
        </>
      );
    }
    if (!access.athlete) return <Text style={styles.sub}>{t('appointments.unavailable')}</Text>;
    if (slot && person)
      return (
        <>
          {summary(slot, person)}
          <Button title={t('appointments.confirm')} loading={mutation.isPending} onPress={submit} />
        </>
      );
    if (!person) return specialistList();
    const slots = options.data?.items ?? [];
    const selectedDate = visitDate(sourceDay + 'T12:00:00Z', 'UTC', i18n.language);
    const commonPlace =
      slots.length && slots.every((item) => item.location === slots[0].location) ? slots[0].location : null;
    return (
      <>
        <View style={styles.selectedPerson}>
          <Person person={person} />
        </View>
        <View style={styles.scheduleHeader}>
          <Text style={styles.heading}>{selectedDate}</Text>
          <Text style={styles.sub}>{zone}</Text>
        </View>
        {commonPlace && <Text style={styles.location}>{commonPlace}</Text>}
        {options.isLoading ? (
          <Text style={styles.sub}>{t('appointments.loading')}</Text>
        ) : options.isError ? (
          failure(options.refetch)
        ) : slots.length ? (
          <>
            <MicroLabel>{t('appointments.times')}</MicroLabel>
            <View style={styles.wrap}>
              {slots.map((item) => (
                <Pressable
                  key={item.id}
                  accessibilityRole="button"
                  onPress={() => {
                    setNotice('');
                    setSlot(item);
                  }}
                  style={({ pressed }) => [styles.timeOption, pressed && styles.pressed]}
                >
                  <Text style={styles.interval}>
                    {fmt(item.starts_at)} – {fmt(item.ends_at)}
                  </Text>
                  {!commonPlace && <Text style={styles.role}>{item.location}</Text>}
                </Pressable>
              ))}
            </View>
          </>
        ) : (
          <View style={styles.empty}>
            <Text style={styles.main}>{t('appointments.noneDay')}</Text>
            {action(t('appointments.again'), () => void options.refetch())}
          </View>
        )}
      </>
    );
  }

  function specialistList() {
    return (
      <>
        {role || list.length > 4 ? (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
            {action(t('appointments.all'), () => setRole(''), role === '')}
            {roles.map((item) =>
              action(t(`appointments.roles.${item}`), () => setRole(item), item === role, item),
            )}
          </ScrollView>
        ) : null}
        {directory.isLoading ? (
          <Text style={styles.sub}>{t('appointments.loading')}</Text>
        ) : directory.isError ? (
          failure(directory.refetch)
        ) : !list.length ? (
          <View style={styles.empty}>
            <Text style={styles.main}>{t('appointments.noneDay')}</Text>
            <Text style={styles.sub}>{t('appointments.changeDay')}</Text>
            {action(t('appointments.again'), () => void directory.refetch())}
          </View>
        ) : (
          <>
            <View>
              <View style={styles.columns}>
                <MicroLabel style={styles.column}>{t('appointments.staff')}</MicroLabel>
                <MicroLabel style={styles.column}>{t('appointments.firstSlot')}</MicroLabel>
              </View>
              {list.map((item) => (
                <Pressable
                  accessibilityRole="button"
                  key={item.id}
                  style={({ pressed }) => [styles.choice, pressed && styles.pressed]}
                  onPress={() => {
                    setNotice('');
                    setPerson(item);
                  }}
                >
                  <View style={styles.identity}>
                    <Person person={item} />
                  </View>
                  <Text style={styles.nextTime}>{fmt(item.next_at)}</Text>
                  <ChevronIcon color={th.textMuted} size={16} />
                </Pressable>
              ))}
            </View>
            {directory.hasNextPage && action(t('appointments.more'), () => void directory.fetchNextPage())}
          </>
        )}
      </>
    );
  }
  const selecting = !person && !booking && result === undefined;
  return (
    <Screen edges={['top', 'bottom']}>
      <ScrollView
        key={result !== undefined ? 'done' : slot ? 'confirm' : person ? 'slots' : 'list'}
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
      >
        {selecting ? (
          pickerHeader
        ) : (
          <>
            <Pressable accessibilityRole="button" disabled={mutation.isPending} onPress={back} hitSlop={8}>
              <Text style={styles.link}>← {t('appointments.back')}</Text>
            </Pressable>
            <Text style={styles.title}>{t(booking ? 'appointments.mine' : 'appointments.title')}</Text>
          </>
        )}
        {!!notice && (
          <Text accessibilityRole="alert" style={styles.warning}>
            {notice}
          </Text>
        )}
        {content()}
      </ScrollView>
    </Screen>
  );
}
const makeStyles = (th: Theme) =>
  StyleSheet.create({
    content: { padding: spacing.screen, paddingBottom: 80, gap: spacing.l },
    columns: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      alignItems: 'center',
      gap: spacing.s,
      paddingBottom: spacing.m,
      paddingTop: spacing.s,
    },
    column: { flexShrink: 1, fontSize: 10, letterSpacing: 1.15 },
    choice: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: spacing.s,
      paddingVertical: spacing.l,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: th.border,
    },
    pressed: { backgroundColor: th.surface2 },
    identity: { flex: 1, minWidth: 0, gap: 4 },
    person: { flexDirection: 'row', alignItems: 'center', gap: spacing.m },
    name: { color: th.text, fontSize: 16, fontFamily: th.font.semibold, letterSpacing: -0.25 },
    role: { color: th.textMuted, fontFamily: th.font.medium, fontSize: 13 },
    initials: { fontFamily: th.font.semibold, fontSize: 16, letterSpacing: 0.4 },
    nextTime: {
      color: th.brandOn,
      fontFamily: th.font.semibold,
      fontSize: 17,
      fontVariant: ['tabular-nums'],
    },
    selectedPerson: {
      paddingVertical: spacing.l,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderBottomWidth: StyleSheet.hairlineWidth,
      borderColor: th.border,
    },
    scheduleHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      flexWrap: 'wrap',
      justifyContent: 'space-between',
      gap: 8,
    },
    location: { fontFamily: th.font.medium, fontSize: 14, color: th.textMuted, marginTop: -8 },
    wrap: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', rowGap: 10 },
    timeOption: {
      width: '48.5%',
      minHeight: 52,
      borderRadius: th.radius.chip,
      borderWidth: 1,
      borderColor: th.border,
      backgroundColor: th.surface,
      padding: 10,
      justifyContent: 'center',
      alignItems: 'center',
      gap: 6,
    },
    interval: { fontFamily: th.font.semibold, fontSize: 15, color: th.text, fontVariant: ['tabular-nums'] },
    empty: { gap: spacing.m, paddingTop: spacing.m },
    card: {
      padding: 16,
      borderWidth: 1,
      borderRadius: th.radius.card,
      borderColor: th.border,
      backgroundColor: th.surface,
      gap: 14,
    },
    chip: {
      justifyContent: 'center',
      alignItems: 'center',
      minHeight: 44,
      borderRadius: 12,
      borderWidth: 1,
      borderColor: th.border,
      paddingHorizontal: 14,
      paddingVertical: 9,
      backgroundColor: th.surface,
    },
    active: { borderColor: th.brand },
    photo: {
      width: 46,
      height: 46,
      borderRadius: 11,
      borderWidth: 1,
      borderColor: th.border,
      alignItems: 'center',
      justifyContent: 'center',
      backgroundColor: th.border,
    },
    title: { fontFamily: th.font.semibold, fontSize: 24, color: th.text },
    heading: { fontFamily: th.font.semibold, fontSize: 19, color: th.text },
    main: { fontFamily: th.font.semibold, fontSize: 15, color: th.text },
    link: { fontFamily: th.font.semibold, fontSize: 15, color: th.brandOn },
    sub: { fontFamily: th.font.regular, fontSize: 14, color: th.textMuted },
    warning: { fontFamily: th.font.semibold, fontSize: 15, color: status.caution },
  });
