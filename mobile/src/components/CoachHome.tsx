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
import { CommentPreview } from '@/components/DailyComments';
import { hasSquadRestrictions, SquadRestrictions } from '@/components/SquadRestrictions';
import { Screen } from '@/components/Screen';
import { StatTile } from '@/components/StatTile';
import { HomeHeader } from '@/components/HomeHeader';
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

  const availabilityTint = availabilityColor(player.availability, th);
  const showRestrictions = hasSquadRestrictions(player);
  const restricted = player.availability === 'modified' || player.availability === 'unavailable';
  const statusLabel = player.availability ? t(`coach.availability.${player.availability}`) : t('availabilityEditor.unknown');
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
      <View style={rowStyles.playerHeader}>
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
          {(restricted && !showRestrictions) || flags.length > 0 ? (
            <View style={rowStyles.flags}>
              {restricted && !showRestrictions && (
                <Text
                  accessibilityLabel={player.icd10_code ? `${statusLabel}, ${player.icd10_code}` : statusLabel}
                  style={[
                    rowStyles.flag,
                    rowStyles.restriction,
                    { color: availabilityTint, backgroundColor: `${availabilityTint}1A` },
                  ]}
                >
                  {player.icd10_code || statusLabel.toUpperCase()}
                </Text>
              )}
              {flags.map(({ label, color }) => (
                <Text key={label} style={[rowStyles.flag, { color }]}>
                  {label.toUpperCase()}
                </Text>
              ))}
            </View>
          ) : !restricted && (
            <Text style={[rowStyles.flag, { color: th.textMuted }]}>
              {statusLabel.toUpperCase()}
            </Text>
          )}
        </View>
        <View style={rowStyles.side}>
          <Text style={[rowStyles.acwr, { color: loadZoneColor(player.load_zone) }]}>
            {player.acwr != null ? player.acwr.toFixed(2) : '—'}
          </Text>
          <View style={[rowStyles.availDot, { backgroundColor: availabilityTint }]} />
        </View>
      </View>
      {showRestrictions && <SquadRestrictions player={player} />}
      <CommentPreview comments={player.daily_comments} />
    </Pressable>
  );
}

export function CoachHome() {
  const th = useTheme();
  const styles = useStyles(makeStyles);
  const { t } = useTranslation();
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

  const onRefresh = useCallback(() => {
    setRefreshing(true);
    void qc.invalidateQueries().finally(() => setRefreshing(false));
  }, [qc]);

  return (
    <Screen>
      <RefreshableScroll refreshing={refreshing} onRefresh={onRefresh} contentContainerStyle={styles.content}>
        <HomeHeader title={t('coach.title')} />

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
  tiles: { flexDirection: 'row', gap: spacing.s, marginVertical: spacing.l },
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
  playerHeader: { flexDirection: 'row', alignItems: 'center', gap: spacing.m },
  row: {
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
  flags: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.s },
  restriction: { paddingHorizontal: 6, paddingVertical: 3, borderRadius: 4, overflow: 'hidden' },
  flag: { fontFamily: th.font.semibold, fontSize: 10, letterSpacing: 0.8 },
  side: { alignItems: 'flex-end', gap: 6 },
  acwr: { fontFamily: th.font.semibold, fontSize: 14 },
  availDot: { width: 8, height: 8, borderRadius: 4 },
});
