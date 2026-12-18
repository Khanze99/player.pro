import { type ComponentRef, useRef, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import Svg, { G, Circle, Line, Polyline, Rect } from 'react-native-svg';
import { useTranslation } from 'react-i18next';

import {
  historyRange,
  lineSegments,
  metrics,
  visibleDays,
  type Metric,
  type WellnessHistory,
} from '@/api/wellnessHistory';
import { spacing, type Theme, useStyles, useTheme } from '@/theme';
import { Segmented } from './Segmented';

const periods = ['7', '14', '28'] as const;
const y = (value: number) => 158 - (value - 1) * 16;
const lower = (key: Metric) => key === 'stress' || key === 'soreness';

export function WellnessTrend({
  data,
  onPeriod,
}: {
  data: WellnessHistory;
  onPeriod: (period: ReturnType<typeof historyRange> | null) => void;
}) {
  const { t, i18n } = useTranslation();
  const th = useTheme();
  const s = useStyles(makeStyles);
  const [selected, setSelected] = useState('');
  const [active, setActive] = useState<Metric[]>(['stress']);
  const [team, setTeam] = useState(true);
  const [cycle, setCycle] = useState(true);
  const [width, setWidth] = useState(0);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const days = visibleDays(data);
  const day = days.find((d) => d.date === selected) ?? days[days.length - 1];
  const colors: Record<Metric, string> = {
    sleep_quality: '#A995FF',
    energy: '#37D5AE',
    soreness: '#FF9176',
    stress: '#F7BD58',
    mood: '#65B8FF',
  };
  const date = (iso: string) =>
    new Date(iso + 'T12:00:00').toLocaleDateString(i18n.language, { day: 'numeric', month: 'short' });
  const time = (iso: string) =>
    new Date(iso).toLocaleTimeString(i18n.language, {
      hour: '2-digit',
      minute: '2-digit',
      timeZone: data.timezone,
    });
  const number = (v: number) => v.toLocaleString(i18n.language, { maximumFractionDigits: 1 });
  const step = Math.max(36, width / Math.max(1, days.length));
  const x = (i: number) => (i + 0.5) * step;
  const periodDays = new Set(cycle ? data.cycle?.period_days : []);
  function toggle(key: Metric) {
    setActive((old) =>
      old.includes(key) ? (old.length === 1 ? old : old.filter((k) => k !== key)) : [...old, key],
    );
  }
  if (!day) return <Text style={s.note}>{t('dashboard.noData')}</Text>;
  return (
    <>
      <Segmented
        options={periods}
        value={periods.find((p) => Number(p) === days.length) ?? '7'}
        labelFor={(p) => t('dashboard.days', { n: Number(p) })}
        onSelect={(p) => {
          setSelected('');
          onPeriod(p === '7' ? null : historyRange(data.today, Number(p)));
        }}
      />
      <View style={s.card}>
        <View style={s.row}>
          <Text style={s.title}>
            {date(data.date_from)} – {date(data.date_to)}
          </Text>
          <Text style={s.note}>
            {t('trend.filled', { n: days.filter((d) => d.values).length, total: days.length })}
          </Text>
        </View>
        <Text style={s.note}>{t('trend.choose')}</Text>
        <View style={s.wrap}>
          {metrics.map((key) => {
            const on = active.includes(key);
            return (
              <Pressable
                key={key}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: on }}
                onPress={() => toggle(key)}
                style={[s.chip, on && { borderColor: colors[key], backgroundColor: colors[key] + '18' }]}
              >
                <View style={[s.dot, { backgroundColor: on ? colors[key] : th.textMuted }]} />
                <Text style={[s.body, on && { color: colors[key] }]}>
                  {t(`breakdown.${key}`)} {lower(key) ? '↓' : '↑'}
                </Text>
              </Pressable>
            );
          })}
        </View>
        <View style={s.row}>
          <Text style={s.body}>{t('trend.average')}</Text>
          <Switch accessibilityLabel={t('trend.average')} value={team} onValueChange={setTeam} />
        </View>
        {data.cycle && (
          <View style={s.row}>
            <Text style={[s.body, { color: '#F49BC9' }]}>{t('trend.period')}</Text>
            <Switch accessibilityLabel={t('trend.period')} value={cycle} onValueChange={setCycle} />
          </View>
        )}
        <View style={s.plot}>
          <View style={{ width: 22 }}>
            {[10, 7, 4, 1].map((v) => (
              <Text key={v} style={[s.axis, { position: 'absolute', top: y(v) - 7 }]}>
                {v}
              </Text>
            ))}
          </View>
          <ScrollView
            horizontal
            ref={scroll}
            showsHorizontalScrollIndicator={false}
            onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
            onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: false })}
          >
            <View style={{ width: step * days.length, height: 214 }}>
              <Svg width={step * days.length} height={170}>
                {[10, 7, 4, 1].map((v) => (
                  <Line key={v} x1={0} x2={step * days.length} y1={y(v)} y2={y(v)} stroke={th.border} />
                ))}
                {days.map((d, i) => (
                  <Rect
                    key={d.date}
                    x={i * step + 2}
                    y={2}
                    width={step - 4}
                    height={166}
                    rx={6}
                    fill={
                      d === day
                        ? th.brandOn
                        : periodDays.has(d.date)
                          ? '#F49BC9'
                          : d.events.some((e) => e.type === 'match')
                            ? th.text
                            : 'transparent'
                    }
                    opacity={d === day ? 0.17 : 0.09}
                  />
                ))}
                {active.flatMap((key) =>
                  (team ? [true, false] : [false]).flatMap((isTeam) => {
                    const series = days.map(
                      (d) => (isTeam ? d.team_average?.values : d.values)?.[key] ?? null,
                    );
                    return lineSegments(series).map((points) => {
                      const id = key + String(isTeam) + points[0].index;
                      return (
                        <G key={id} opacity={isTeam ? 0.65 : 1}>
                          {points.length > 1 && (
                            <Polyline
                              points={points.map((p) => x(p.index) + ',' + y(p.value)).join(' ')}
                              fill="none"
                              stroke={colors[key]}
                              strokeWidth={isTeam ? 1.7 : 2.6}
                              strokeDasharray={isTeam ? '5 4' : undefined}
                              strokeLinejoin="round"
                            />
                          )}
                          {points.map((p) => (
                            <Circle
                              key={p.index}
                              cx={x(p.index)}
                              cy={y(p.value)}
                              r={isTeam ? 2 : days[p.index] === day ? 5 : 3}
                              fill={isTeam || days[p.index] === day ? colors[key] : th.surface}
                              stroke={colors[key]}
                              strokeWidth={1.8}
                            />
                          ))}
                        </G>
                      );
                    });
                  }),
                )}
              </Svg>
              <View style={[StyleSheet.absoluteFill, s.plot]}>
                {days.map((d) => (
                  <Pressable
                    key={d.date}
                    style={[s.day, { width: step }]}
                    onPress={() => setSelected(d.date)}
                    accessibilityRole="button"
                    accessibilityState={{ selected: d === day }}
                    accessibilityLabel={date(d.date)}
                  >
                    <Text style={[s.body, d === day && { color: th.brandOn, fontFamily: th.font.bold }]}>
                      {Number(d.date.slice(-2))}
                    </Text>
                    <Text style={[s.axis, periodDays.has(d.date) && { color: '#F49BC9' }]}>
                      {d.events.some((e) => e.type === 'match') ? '⚑' : d.events.length ? '•' : ''}
                      {periodDays.has(d.date) ? ' ▬' : ''}
                    </Text>
                  </Pressable>
                ))}
              </View>
            </View>
          </ScrollView>
        </View>
        <Text style={s.note}>{t('trend.legend')}</Text>
      </View>
      <View style={s.card}>
        <View style={s.row}>
          <Text style={s.title}>{date(day.date)}</Text>
          <Text style={s.note}>{day.submitted_at ? time(day.submitted_at) : t('trend.missing')}</Text>
        </View>
        {day.events.map((e) => (
          <Text key={e.id} style={s.body}>
            {time(e.planned_start)} · {t(`calendar.types.${e.type}`)}
            {e.title ? ' · ' + e.title : ''}
          </Text>
        ))}
        {periodDays.has(day.date) && <Text style={{ color: '#F49BC9' }}>{t('trend.period')}</Text>}
        <View style={s.row}>
          <Text style={[s.note, s.flex]}>{t('trend.scale')}</Text>
          <Text style={[s.axis, s.value]}>{t('trend.player')}</Text>
          {team && (
            <>
              <Text style={[s.axis, s.value]}>{t('trend.team')}</Text>
              <Text style={[s.axis, s.value]}>Δ</Text>
            </>
          )}
        </View>
        {metrics.map((k) => {
          const own = day.values?.[k],
            mean = day.team_average?.values[k];
          const diff = own == null || mean == null ? null : Math.round((own - mean) * 10) / 10;
          return (
            <View style={s.row} key={k}>
              <Text style={[s.body, s.flex, active.includes(k) && { color: colors[k] }]}>
                {t(`breakdown.${k}`)}
              </Text>
              <Text style={[s.body, s.value]}>{own ?? '—'}</Text>
              {team && (
                <>
                  <Text style={[s.body, s.value]}>{mean == null ? '—' : number(mean)}</Text>
                  <Text style={[s.body, s.value]}>
                    {diff == null ? '—' : (diff > 0 ? '+' : '') + number(diff)}
                  </Text>
                </>
              )}
            </View>
          );
        })}
        {team && <Text style={s.note}>{t('trend.count', { n: day.team_average?.count ?? 0 })}</Text>}
      </View>
    </>
  );
}

const makeStyles = (th: Theme) =>
  StyleSheet.create({
    card: {
      padding: spacing.m,
      gap: spacing.m,
      backgroundColor: th.surface,
      borderRadius: th.radius.card,
      borderColor: th.border,
      borderWidth: 1,
    },
    row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 4 },
    flex: { flex: 1 },
    plot: { flexDirection: 'row' },
    day: { alignItems: 'center', justifyContent: 'flex-end', gap: 4, paddingBottom: 4 },
    dot: { width: 7, height: 7, borderRadius: 4 },
    wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s },
    chip: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 6,
      borderRadius: th.radius.chip,
      borderWidth: 1,
      borderColor: th.borderBright,
      paddingHorizontal: 10,
      minHeight: 36,
    },
    title: { fontFamily: th.font.semibold, color: th.text, fontSize: 15 },
    body: { fontFamily: th.font.medium, color: th.text, fontSize: 13 },
    note: { fontFamily: th.font.regular, color: th.textMuted, fontSize: 12, lineHeight: 17 },
    axis: { fontFamily: th.font.medium, color: th.textMuted, fontSize: 11 },
    value: { width: '20%', textAlign: 'right' },
  });
