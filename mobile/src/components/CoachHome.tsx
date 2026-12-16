// «Дом» тренера/админа: Squad Status — состояние состава на сегодня (раздел 3.2 ТЗ).
// Красные зоны сервер сортирует наверх. Приглашения в клуб живут в профиле:
// это админское действие, а не часть ежедневной картины состава.

import { useQueryClient } from '@tanstack/react-query';
import { Image } from 'expo-image';
import { useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { useAvatar, useMyTeams, useSquadStatus } from '@/api/hooks';
import type { SquadPlayer } from '@/api/types';
import { activeTeamStore } from '@/auth/activeTeam';
import { BirthdayBadge } from '@/components/BirthdayBadge';
import { RefreshableScroll } from '@/components/PullToRefresh';
import { Screen } from '@/components/Screen';
import { StatTile } from '@/components/StatTile';
import { NotificationBell } from '@/components/NotificationBell';
import { TeamBadge } from '@/components/TeamBadge';
import { ScreenTitle } from '@/components/Typography';
import { loadZoneColor, readinessColor, spacing, type Theme, useStyles, useTheme } from '@/theme';

function availabilityColor(status: SquadPlayer['availability'], th: Theme): string {
  switch (status) {
    case 'full':
      return th.good;
    case 'modified':
      return th.caution;
    case 'unavailable':
      return th.risk;
    default:
      return th.low;
  }
}

export function PlayerRow({ player, last, isToday = true }: { player: SquadPlayer; last: boolean; isToday?: boolean }) {
  const th = useTheme();
  const rowStyles = useStyles(makeRowStyles);
  const { t } = useTranslation();
  const router = useRouter();
  const zoneColor = readinessColor(player.readiness_zone);
  const avatar = useAvatar(player.avatar_url);
  const [brokenUrl, setBrokenUrl] = useState<string | null>(null);
  const photo = player.avatar_url && player.avatar_url !== brokenUrl ? avatar.data : null;

  const flags: { label: string; color: string }[] = [];
  if (!player.wellness_filled) flags.push({ label: t('coach.noSurvey'), color: th.textMuted });
  if (player.active_injury) flags.push({ label: t('coach.injury'), color: th.risk });
  if (player.has_pain_points) flags.push({ label: t('coach.painFlag'), color: th.caution });
  if (player.hr_flag) flags.push({ label: t('coach.hrFlag'), color: th.caution });
  if (player.on_period) flags.push({ label: t('coach.onPeriod'), color: th.risk });

  return (
    <Pressable
      onPress={() =>
        router.push({ pathname: '/athlete/[id]', params: { id: player.athlete_id, name: player.name } })
      }
      accessibilityRole="button"
      style={[rowStyles.row, last && { borderBottomWidth: 0 }]}
    >
      <View style={[rowStyles.badge, { borderColor: zoneColor }]}>
        {photo ? (
          <Image
            source={{ uri: photo }}
            style={rowStyles.avatar}
            contentFit="cover"
            cachePolicy="memory"
            onError={() => setBrokenUrl(player.avatar_url ?? null)}
          />
        ) : null}
        <Text
          style={[
            rowStyles.badgeText,
            { color: player.readiness != null ? th.text : th.textMuted },
            photo && [rowStyles.score, { borderColor: zoneColor }],
          ]}
        >
          {player.readiness ?? '—'}
        </Text>
      </View>
      <View style={rowStyles.main}>
        <View style={rowStyles.nameRow}>
          <Text style={rowStyles.name} numberOfLines={1}>
            {player.name}
          </Text>
          {player.is_birthday ? <BirthdayBadge today={isToday} /> : null}
        </View>
        {player.is_birthday ? (
          <Text style={rowStyles.birthday}>{t(isToday ? 'birthday.today' : 'birthday.onDate')}</Text>
        ) : null}
        {flags.length > 0 ? (
          <View style={rowStyles.flags}>
            {flags.map(({ label, color }) => (
              <Text key={label} style={[rowStyles.flag, { color }]}>
                {label.toUpperCase()}
              </Text>
            ))}
          </View>
        ) : (
          <Text style={[rowStyles.flag, { color: th.textMuted }]}>
            {(player.availability ? t(`coach.availability.${player.availability}`) : t('availabilityEditor.unknown')).toUpperCase()}
          </Text>
        )}
      </View>
      <View style={rowStyles.side}>
        <Text style={[rowStyles.acwr, { color: loadZoneColor(player.load_zone) }]}>
          {player.acwr != null ? player.acwr.toFixed(2) : '—'}
        </Text>
        <View style={[rowStyles.availDot, { backgroundColor: availabilityColor(player.availability, th) }]} />
      </View>
    </Pressable>
  );
}

export function CoachHome() {
  const th = useTheme();
  const styles = useStyles(makeStyles);
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const [refreshing, setRefreshing] = useState(false);

  const teams = useMyTeams();
  const storedTeamId = activeTeamStore((s) => s.activeTeamId);
  const activeTeamId = storedTeamId ?? teams.data?.[0]?.id;
  const squad = useSquadStatus(activeTeamId);

  const players = squad.data?.players ?? [];
  const readyCount = players.filter((p) => p.readiness_zone === 'green').length;
  const riskCount = players.filter((p) => p.readiness_zone === 'red' || p.active_injury).length;
  const filledCount = players.filter((p) => p.wellness_filled).length;

  const dateLabel = new Date()
    .toLocaleDateString(i18n.language, { weekday: 'long', day: 'numeric', month: 'long' })
    .toUpperCase();

  const onRefresh = useCallback(() => {
    setRefreshing(true);
    void qc.invalidateQueries().finally(() => setRefreshing(false));
  }, [qc]);

  return (
    <Screen>
      <RefreshableScroll refreshing={refreshing} onRefresh={onRefresh} contentContainerStyle={styles.content}>
        <View style={styles.header}>
          <View>
            <Text style={styles.date}>{dateLabel}</Text>
            <ScreenTitle>{t('coach.title')}</ScreenTitle>
          </View>
          <View style={styles.headerRight}>
            <TeamBadge inline />
            <NotificationBell />
          </View>
        </View>

        <View style={styles.tiles}>
          <StatTile label={t('coach.ready')} value={String(readyCount)} accent={th.good} />
          <StatTile label={t('coach.risk')} value={String(riskCount)} accent={th.risk} />
          <StatTile
            label={t('coach.surveys')}
            value={`${filledCount}/${players.length}`}
            accent={th.brandOn}
          />
        </View>

        {players.length > 0 ? (
          <View style={styles.list}>
            {players.map((player, i) => (
              <PlayerRow key={player.athlete_id} player={player} last={i === players.length - 1} isToday={squad.data?.is_today ?? true} />
            ))}
          </View>
        ) : (
          <View style={styles.empty}>
            <Text style={styles.emptyTitle}>{t('coach.empty')}</Text>
            <Text style={styles.emptyHint}>{t('coach.emptyHint')}</Text>
          </View>
        )}
      </RefreshableScroll>
    </Screen>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  content: { padding: spacing.screen, paddingBottom: 40 },
  header: {
    marginBottom: spacing.l,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
  },
  headerRight: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    alignItems: 'center',
    gap: spacing.s,
    marginTop: -6,
    maxWidth: '60%',
    flexShrink: 1,
  },
  date: {
    fontFamily: th.font.semibold,
    fontSize: 11,
    color: th.textMuted,
    letterSpacing: 1.4,
    marginBottom: 4,
  },
  tiles: { flexDirection: 'row', gap: spacing.s, marginBottom: spacing.l },
  list: {
    backgroundColor: th.surface,
    borderWidth: 1,
    borderColor: th.border,
    borderRadius: th.radius.card,
  },
  empty: { alignItems: 'center', paddingVertical: spacing.xxl, gap: spacing.s },
  emptyTitle: { fontFamily: th.font.semibold, fontSize: 16, color: th.text },
  emptyHint: {
    fontFamily: th.font.regular,
    fontSize: 14,
    color: th.textMuted,
    textAlign: 'center',
    maxWidth: 280,
  },
});

const makeRowStyles = (th: Theme) => StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.m,
    paddingHorizontal: spacing.l,
    paddingVertical: spacing.m,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: th.border,
  },
  badge: {
    width: 46,
    height: 46,
    borderRadius: 12,
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatar: { width: 40, height: 40, borderRadius: 9 },
  score: {
    position: 'absolute',
    bottom: -7,
    borderWidth: 1,
    borderRadius: 10,
    backgroundColor: th.surface,
    minWidth: 28,
    paddingHorizontal: 4,
    fontSize: 11,
    lineHeight: 17,
    textAlign: 'center',
  },
  badgeText: { fontFamily: th.font.display, fontSize: 15 },
  main: { flex: 1, minWidth: 0, gap: 3 },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  name: { fontFamily: th.font.semibold, fontSize: 15, color: th.text, flexShrink: 1 },
  birthday: { fontFamily: th.font.medium, fontSize: 11, color: th.brandOn },
  flags: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s },
  flag: { fontFamily: th.font.semibold, fontSize: 10, letterSpacing: 0.8 },
  side: { alignItems: 'flex-end', gap: 6 },
  acwr: { fontFamily: th.font.semibold, fontSize: 14 },
  availDot: { width: 8, height: 8, borderRadius: 4 },
});
