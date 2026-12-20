import { Image } from 'expo-image';
import { useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { useTranslation } from 'react-i18next';

import { daysAgoISO } from '@/api/dates';
import { groupBy, sumMacros, type AthleteDiary, type CompletedSet, type DiarySection } from '@/api/diary';
import { useAthleteDiary, useTeamWellnessHistory, useAvatar, useDiaryAccess, useSquadStatus } from '@/api/hooks';
import type { MacroTotals, SquadPlayer } from '@/api/types';
import { WellnessTrend } from '@/components/WellnessTrend';
import { ExerciseThumb } from '@/components/ExerciseThumb';
import { Field } from '@/components/Field';
import { ChevronIcon } from '@/components/Icons';
import { Screen } from '@/components/Screen';
import { Segmented } from '@/components/Segmented';
import { TeamBadge } from '@/components/TeamBadge';
import { MicroLabel, ScreenTitle } from '@/components/Typography';
import { spacing, type Theme, useStyles, useTheme } from '@/theme';

function Player({
  player,
  onPress,
  selected = false,
}: {
  player: SquadPlayer;
  onPress: () => void;
  selected?: boolean;
}) {
  const styles = useStyles(makeStyles);
  const th = useTheme();
  const { t } = useTranslation();
  const avatar = useAvatar(player.avatar_url);
  const [failed, setFailed] = useState(false);
  return (
    <Pressable onPress={onPress} accessibilityRole="button" style={styles.row}>
      {avatar.data && !failed ? (
        <Image source={{ uri: avatar.data }} style={styles.photo} onError={() => setFailed(true)} />
      ) : (
        <View style={styles.photo}>
          <Text style={styles.accent}>
            {player.name
              .split(' ')
              .slice(0, 2)
              .map((w) => w[0])
              .join('')}
          </Text>
        </View>
      )}
      <View style={styles.flex}>
        <Text style={styles.bold}>{player.name}</Text>
        {player.position && <Text style={styles.muted}>{player.position}</Text>}
      </View>
      {selected ? (
        <Text style={styles.accent}>{t('diary.change')}</Text>
      ) : (
        <ChevronIcon color={th.textMuted} />
      )}
    </Pressable>
  );
}

function useDateLabel() {
  const { i18n } = useTranslation();
  return (day: string) =>
    new Date(day + 'T12:00:00').toLocaleDateString(i18n.language, {
      day: 'numeric',
      month: 'short',
      year: day.slice(0, 4) === String(new Date().getFullYear()) ? undefined : 'numeric',
    });
}

function Training({ item }: { item: AthleteDiary['workouts'][number] }) {
  const { t, i18n } = useTranslation();
  const styles = useStyles(makeStyles);
  const format = (set: CompletedSet) =>
    [
      set.reps != null && t('diary.reps', { n: set.reps }),
      set.weight_kg != null && t('diary.kg', { n: set.weight_kg }),
      set.duration_sec != null && t('diary.sec', { n: set.duration_sec }),
    ]
      .filter(Boolean)
      .join(' × ') || '✓';
  return (
    <View style={styles.card}>
      <Text style={styles.bold}>{item.name || t('diary.individual')}</Text>
      <Text style={styles.accent}>
        {t('diary.minutes', { n: item.minutes })}
        {item.exertion != null && `  ·  RPE ${item.exertion}/10`}
      </Text>
      {groupBy(item.sets, (set) => set.position).map(([position, sets]) => {
        const first = sets[0];
        const lang = i18n.language.split('-')[0];
        const name = lang === 'ru' ? first.name_ru : lang === 'es' ? first.name_es : first.name_en;
        return (
          <View style={styles.line} key={position}>
            <View style={styles.row}>
              {first.has_image && (
                <ExerciseThumb exercise={{ id: first.exercise_id, has_image: first.has_image }} />
              )}
              <Text style={[styles.text, styles.flex]}>{name || first.name_en}</Text>
            </View>
            <View style={styles.sets}>
              {sets.map((set) => (
                <View key={set.set_index} style={styles.set}>
                  <Text style={styles.accent}>{set.set_index + 1}</Text>
                  <Text style={styles.text}>{format(set)}</Text>
                </View>
              ))}
            </View>
          </View>
        );
      })}
      {!item.sets.length && <Text style={styles.muted}>{t('diary.noSets')}</Text>}
    </View>
  );
}

function Macros({ values, highlight = false }: { values: MacroTotals; highlight?: boolean }) {
  const { t } = useTranslation();
  const styles = useStyles(makeStyles);
  return (
    <Text style={highlight ? styles.accent : styles.muted}>
      {t('diary.kcal', { n: Math.round(values.kcal) })}
      {'  ·  '}
      {t('nutrition.macroShort', {
        p: t('diary.grams', { n: values.protein }),
        f: t('diary.grams', { n: values.fat }),
        c: t('diary.grams', { n: values.carbs }),
      })}
    </Text>
  );
}

function Records({ data, section }: { data: AthleteDiary; section: keyof AthleteDiary }) {
  const styles = useStyles(makeStyles);
  const { t } = useTranslation();
  const label = useDateLabel();
  if (!data[section].length) return <Text style={styles.muted}>{t(`diary.empty_${section}`)}</Text>;
  if (section === 'workouts')
    return groupBy(data.workouts, (w) => w.day).map(([day, items]) => (
      <View key={day} style={styles.stack}>
        <MicroLabel>{label(day)}</MicroLabel>
        {items.map((item) => (
          <Training key={item.event_id} item={item} />
        ))}
      </View>
    ));
  return groupBy(data.meals, (m) => m.day).map(([day, entries]) => (
    <View key={day} style={styles.stack}>
      <MicroLabel>{label(day)}</MicroLabel>
      <View style={styles.card}>
        <View style={styles.stack}>
          <Text style={styles.bold}>{t('diary.dayTotal')}</Text>
          <Macros values={sumMacros(entries)} highlight />
        </View>
        {(['breakfast', 'lunch', 'dinner', 'snack'] as const).map((meal) => {
          const foods = entries.filter((entry) => entry.meal === meal);
          return foods.length ? (
            <View key={meal} style={styles.line}>
              <Text style={styles.bold}>{t(`nutrition.meal.${meal}`)}</Text>
              <Macros values={sumMacros(foods)} highlight />
              {foods.map((food, i) => (
                <View key={i}>
                  <View style={styles.row}>
                    <Text style={[styles.text, styles.flex]}>{food.name}</Text>
                    <Text style={styles.text}>{t('diary.grams', { n: food.grams })}</Text>
                  </View>
                  <Macros values={food} />
                </View>
              ))}
            </View>
          ) : null;
        })}
      </View>
    </View>
  ));
}

function Retry({ retry }: { retry: () => void }) {
  const { t } = useTranslation();
  const styles = useStyles(makeStyles);
  return (
    <Pressable accessibilityRole="button" onPress={retry} style={styles.card}>
      <Text style={styles.muted}>{t('common.error')}</Text>
      <Text style={styles.accent}>{t('common.retry')}</Text>
    </Pressable>
  );
}

function Week({
  teamId,
  player,
  sections,
  change,
}: {
  teamId: string;
  player: SquadPlayer;
  sections: DiarySection[];
  change: () => void;
}) {
  const { t } = useTranslation();
  const styles = useStyles(makeStyles);
  const label = useDateLabel();
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState(sections[0]);
  const section = sections.includes(selected) ? selected : sections[0];
  const end = daysAgoISO(offset);
  const [period, setPeriod] = useState<{ from: string; to: string } | null>(null);
  const diary = useAthleteDiary(teamId, player.athlete_id, end, section !== 'wellness');
  const history = useTeamWellnessHistory(teamId, player.athlete_id, period, section === 'wellness');
  const { refetch, isRefetching } = section === 'wellness' ? history : diary;
  useFocusEffect(
    useCallback(() => {
      void refetch({ cancelRefetch: false });
    }, [refetch]),
  );
  return (
    <ScrollView
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={isRefetching} onRefresh={() => void refetch()} />}
    >
      <View style={styles.card}>
        <Player player={player} onPress={change} selected />
      </View>
      {sections.length > 1 && (
        <Segmented
          compact
          options={sections}
          value={section}
          onSelect={setSelected}
          labelFor={(key) => t(`diary.${key}`)}
        />
      )}
      {section === 'wellness' ? (
        history.isError ? (
          <Retry retry={() => void history.refetch()} />
        ) : history.data ? (
          <WellnessTrend data={history.data} loading={history.isPlaceholderData} onPeriod={setPeriod} />
        ) : (
          <ActivityIndicator />
        )
      ) : (
        <>
          <View style={styles.row}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={t('diary.prev')}
              style={styles.arrow}
              onPress={() => setOffset(offset + 7)}
            >
              <Text style={styles.bold}>‹</Text>
            </Pressable>
            <Text style={[styles.bold, styles.flex, styles.center]}>
              {label(daysAgoISO(offset + 6))} – {label(end)}
            </Text>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={t('diary.next')}
              disabled={!offset}
              style={[styles.arrow, !offset && styles.disabled]}
              onPress={() => setOffset(offset - 7)}
            >
              <Text style={styles.bold}>›</Text>
            </Pressable>
          </View>
          {diary.isError ? (
            <Retry retry={() => void diary.refetch()} />
          ) : diary.data ? (
            <Records section={section} data={diary.data} />
          ) : (
            <ActivityIndicator />
          )}
        </>
      )}
    </ScrollView>
  );
}

export default function Analytics() {
  const styles = useStyles(makeStyles);
  const { t } = useTranslation();
  const { teamId, sections } = useDiaryAccess();
  return (
    <Screen>
      <View style={styles.header}>
        <ScreenTitle>{t('diary.title')}</ScreenTitle>
        <TeamBadge />
      </View>
      {teamId && sections.length > 0 ? (
        <TeamAnalytics key={teamId} teamId={teamId} sections={sections} />
      ) : (
        <View style={styles.content}>
          <Text style={styles.muted}>{t(teamId ? 'diary.unavailable' : 'diary.noTeam')}</Text>
        </View>
      )}
    </Screen>
  );
}

function TeamAnalytics({ teamId, sections }: { teamId: string; sections: DiarySection[] }) {
  const styles = useStyles(makeStyles);
  const { t } = useTranslation();
  const router = useRouter();
  const params = useLocalSearchParams<{ athlete?: string; team?: string }>();
  const [search, setSearch] = useState('');
  const squad = useSquadStatus(teamId);
  const players = squad.data?.players ?? [];
  const selected = params.team === teamId && players.find((p) => p.athlete_id === params.athlete);
  const filtered = players.filter((p) => p.name.toLowerCase().includes(search.trim().toLowerCase()));

  if (squad.isError) return <Retry retry={() => void squad.refetch()} />;
  if (squad.isPending) return <ActivityIndicator />;
  if (!players.length) {
    return (
      <View style={styles.content}>
        <Text style={styles.muted}>{t('coach.empty')}</Text>
      </View>
    );
  }
  if (selected) return (
    <Week
      key={teamId + selected.athlete_id}
      teamId={teamId}
      player={selected}
      sections={sections}
      change={() => {
        setSearch('');
        router.setParams({ athlete: '' });
      }}
    />
  );
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.content}>
      <Field
        label={t('diary.pick')}
        placeholder={t('diary.search')}
        value={search}
        onChangeText={setSearch}
      />
      {!filtered.length ? (
        <Text style={styles.muted}>{t('diary.noPlayers')}</Text>
      ) : (
        <View style={styles.card}>
          {filtered.map((player) => (
            <Player
              key={player.athlete_id}
              player={player}
              onPress={() => router.setParams({ team: teamId, athlete: player.athlete_id })}
            />
          ))}
        </View>
      )}
    </ScrollView>
  );
}

const makeStyles = (th: Theme) =>
  StyleSheet.create({
    flex: { flex: 1 },
    sets: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s },
    set: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: spacing.s,
      backgroundColor: th.surface2,
      padding: spacing.s,
      borderRadius: th.radius.control,
    },
    center: { textAlign: 'center' },
    header: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      padding: spacing.screen,
      paddingBottom: 0,
    },
    content: { padding: spacing.screen, gap: spacing.l, paddingBottom: 40 },
    stack: { gap: spacing.s },
    card: {
      backgroundColor: th.surface,
      borderRadius: th.radius.card,
      borderWidth: 1,
      borderColor: th.border,
      padding: spacing.l,
      gap: spacing.l,
    },
    row: { flexDirection: 'row', alignItems: 'center', gap: spacing.m },
    line: { borderTopWidth: 1, borderColor: th.border, paddingTop: spacing.m, gap: spacing.s },
    photo: {
      width: 42,
      height: 42,
      borderRadius: 12,
      backgroundColor: th.surface2,
      alignItems: 'center',
      justifyContent: 'center',
    },
    arrow: {
      width: 42,
      height: 42,
      borderRadius: th.radius.control,
      backgroundColor: th.surface2,
      alignItems: 'center',
      justifyContent: 'center',
    },
    disabled: { opacity: 0.3 },
    bold: { color: th.text, fontSize: 15, fontFamily: th.font.semibold },
    text: { color: th.text, fontSize: 14, fontFamily: th.font.regular },
    accent: { color: th.brandOn, fontSize: 13, fontFamily: th.font.semibold },
    muted: { color: th.textMuted, fontSize: 13, fontFamily: th.font.regular, lineHeight: 19 },
  });
