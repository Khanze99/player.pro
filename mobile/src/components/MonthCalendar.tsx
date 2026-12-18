// Месячная сетка календаря: точки-события по типам, выбор дня, листание месяцев.
// Неделя с понедельника, все даты — локальные (см. toLocalISO).

import { useMemo } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { toLocalISO } from '@/api/dates';
import { ChevronIcon } from '@/components/Icons';
import { spacing, type Theme, useStyles, useTheme } from '@/theme';

interface Props {
  month: Date; // любой день нужного месяца
  selected: string; // локальная ISO-дата
  selectedEnd?: string;
  minDate?: string;
  maxDate?: string;
  today?: string;
  marks?: Record<string, string[]>; // дата → цвета точек (до 3 рисуем)
  // Дни месячных (отмечаются в опросе, cycle.on_period) — неяркая красная
  // подложка ячейки, без точки и без тапа: просто видно, без взаимодействия.
  periodDays?: Set<string>;
  onSelectDay: (iso: string) => void;
  onChangeMonth: (delta: 1 | -1) => void;
}

export function MonthCalendar({
  month,
  selected,
  selectedEnd,
  minDate,
  maxDate,
  today,
  marks,
  periodDays,
  onSelectDay,
  onChangeMonth,
}: Props) {
  const th = useTheme();
  const styles = useStyles(makeStyles);
  const { i18n, t } = useTranslation();
  const todayIso = today ?? toLocalISO(new Date());
  const currentMonth = toLocalISO(month).slice(0, 7);
  const atStart = !!minDate && currentMonth <= minDate.slice(0, 7);
  const atEnd = !!maxDate && currentMonth >= maxDate.slice(0, 7);

  const { title, weekdays, cells } = useMemo(() => {
    const year = month.getFullYear();
    const monthIdx = month.getMonth();
    const first = new Date(year, monthIdx, 1);
    const offset = (first.getDay() + 6) % 7; // понедельник — первый
    const daysInMonth = new Date(year, monthIdx + 1, 0).getDate();

    const dayCells: ({ day: number; iso: string } | null)[] = [
      ...Array.from({ length: offset }, () => null),
      ...Array.from({ length: daysInMonth }, (_, i) => ({
        day: i + 1,
        iso: toLocalISO(new Date(year, monthIdx, i + 1)),
      })),
    ];
    while (dayCells.length % 7 !== 0) dayCells.push(null);

    // Понедельник 2026-01-05 — опорная неделя для локализованных сокращений дней
    const names = Array.from({ length: 7 }, (_, i) =>
      new Date(2026, 0, 5 + i)
        .toLocaleDateString(i18n.language, { weekday: 'short' })
        .replace('.', '')
        .toUpperCase(),
    );

    return {
      title: first.toLocaleDateString(i18n.language, { month: 'long', year: 'numeric' }).toUpperCase(),
      weekdays: names,
      cells: dayCells,
    };
  }, [month, i18n.language]);

  return (
    <View style={styles.root}>
      <View style={styles.header}>
        <Pressable
          onPress={() => onChangeMonth(-1)}
          disabled={atStart}
          accessibilityLabel={t('calendar.previousMonth')}
          hitSlop={10}
          accessibilityRole="button"
          style={[styles.navButton, atStart && styles.disabled]}
        >
          <View style={{ transform: [{ rotate: '180deg' }] }}>
            <ChevronIcon color={th.textMuted} />
          </View>
        </Pressable>
        <Text style={styles.title}>{title}</Text>
        <Pressable
          onPress={() => onChangeMonth(1)}
          disabled={atEnd}
          accessibilityLabel={t('calendar.nextMonth')}
          hitSlop={10}
          accessibilityRole="button"
          style={[styles.navButton, atEnd && styles.disabled]}
        >
          <ChevronIcon color={th.textMuted} />
        </Pressable>
      </View>

      <View style={styles.week}>
        {weekdays.map((name, i) => (
          <Text key={i} style={styles.weekday}>
            {name}
          </Text>
        ))}
      </View>

      <View style={styles.grid}>
        {cells.map((cell, i) => {
          if (!cell) return <View key={i} style={styles.cell} />;
          const isSelected = cell.iso === selected || cell.iso === selectedEnd;
          const inRange = !!selectedEnd && cell.iso > selected && cell.iso < selectedEnd;
          const disabled = (!!minDate && cell.iso < minDate) || (!!maxDate && cell.iso > maxDate);
          const isToday = cell.iso === todayIso;
          const isPeriod = periodDays?.has(cell.iso) ?? false;
          const dots = marks?.[cell.iso]?.slice(0, 3) ?? [];
          return (
            <Pressable
              key={i}
              style={[styles.cell, disabled && styles.disabled]}
              disabled={disabled}
              onPress={() => onSelectDay(cell.iso)}
              accessibilityRole="button"
              accessibilityLabel={cell.iso}
              accessibilityState={{ selected: isSelected || inRange, disabled }}
            >
              <View
                style={[
                  styles.dayWrap,
                  inRange && { backgroundColor: `${th.brandOn}20` },
                  isPeriod && !isSelected && { backgroundColor: `${th.risk}26` },
                  isSelected && styles.daySelected,
                ]}
              >
                <Text
                  style={[
                    styles.day,
                    isToday && !isSelected && { color: th.brandOn },
                    isSelected && styles.dayTextSelected,
                  ]}
                >
                  {cell.day}
                </Text>
                {marks && (
                  <View style={styles.dots}>
                    {dots.map((dotColor, j) => (
                      <View key={j} style={[styles.dot, { backgroundColor: dotColor }]} />
                    ))}
                  </View>
                )}
              </View>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  root: {
    backgroundColor: th.surface,
    borderWidth: 1,
    borderColor: th.border,
    borderRadius: th.radius.card,
    padding: spacing.m,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: spacing.m,
  },
  navButton: { padding: spacing.s },
  disabled: { opacity: 0.3 },
  title: { fontFamily: th.font.semibold, fontSize: 13, color: th.text, letterSpacing: 1.2 },
  week: { flexDirection: 'row', marginBottom: spacing.s },
  weekday: {
    flex: 1,
    textAlign: 'center',
    fontFamily: th.font.semibold,
    fontSize: 10,
    color: th.textMuted,
    letterSpacing: 0.8,
  },
  grid: { flexDirection: 'row', flexWrap: 'wrap' },
  cell: { width: `${100 / 7}%`, alignItems: 'center', paddingVertical: 3 },
  dayWrap: {
    width: 40,
    maxWidth: '100%',
    height: 44,
    borderRadius: th.radius.control,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 3,
  },
  daySelected: { backgroundColor: th.brand },
  day: { fontFamily: th.font.medium, fontSize: 14, color: th.text },
  dayTextSelected: { color: th.onBrand, fontFamily: th.font.semibold },
  dots: { flexDirection: 'row', gap: 3, height: 4 },
  dot: { width: 4, height: 4, borderRadius: 2 },
});
