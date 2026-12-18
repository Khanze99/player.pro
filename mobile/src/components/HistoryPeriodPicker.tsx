import { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { historyBounds, type HistoryPeriod } from '@/api/wellnessHistory';
import { spacing, type Theme, useStyles, useTheme } from '@/theme';
import { CalendarIcon, ChevronIcon } from './Icons';
import { MonthCalendar } from './MonthCalendar';

interface Props {
  value: HistoryPeriod;
  today: string;
  loading: boolean;
  onChange: (period: HistoryPeriod) => void;
}

export function HistoryPeriodPicker({ value, today, loading, onChange }: Props) {
  const { t, i18n } = useTranslation();
  const th = useTheme();
  const s = useStyles(makeStyles);
  const [month, setMonth] = useState<Date | null>(null);
  const [anchor, setAnchor] = useState<string | null>(null);
  const bounds = historyBounds(today, anchor);
  const format = (iso: string, showYear = true) =>
    new Date(iso + 'T12:00:00').toLocaleDateString(i18n.language, {
      day: 'numeric',
      month: 'short',
      year: showYear ? 'numeric' : undefined,
    });
  const differentYears = value.from.slice(0, 4) !== value.to.slice(0, 4);
  const label = anchor
    ? format(anchor) + ' – …'
    : value.from === value.to
      ? format(value.from)
      : format(value.from, differentYears) + ' – ' + format(value.to);

  function select(iso: string) {
    if (iso < bounds.minDate || iso > bounds.maxDate) return;
    if (!anchor) {
      setAnchor(iso);
      return;
    }
    const next = iso < anchor ? { from: iso, to: anchor } : { from: anchor, to: iso };
    setAnchor(null);
    setMonth(null);
    if (next.from !== value.from || next.to !== value.to) onChange(next);
  }

  return (
    <View style={s.root}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={t('trend.chooseDates') + ', ' + label}
        accessibilityState={{ expanded: !!month, busy: loading }}
        disabled={loading}
        style={s.trigger}
        onPress={() => {
          setAnchor(null);
          setMonth(month ? null : new Date(value.to + 'T12:00:00'));
        }}
      >
        <CalendarIcon size={20} color={th.brandOn} />
        <Text style={s.label}>{label}</Text>
        {loading ? (
          <ActivityIndicator size="small" color={th.brandOn} />
        ) : month ? (
          <Text style={s.cancel}>{t('common.cancel')}</Text>
        ) : (
          <View style={{ transform: [{ rotate: '90deg' }] }}>
            <ChevronIcon color={th.textMuted} />
          </View>
        )}
      </Pressable>
      {month && (
        <>
          <Text accessibilityLiveRegion="polite" style={s.hint}>
            {t(anchor ? 'trend.secondDate' : 'trend.firstDate')}
          </Text>
          <MonthCalendar
            month={month}
            today={today}
            {...bounds}
            selected={anchor ?? value.from}
            selectedEnd={anchor ? undefined : value.to}
            onSelectDay={select}
            onChangeMonth={(delta) => setMonth(new Date(month.getFullYear(), month.getMonth() + delta, 1))}
          />
        </>
      )}
    </View>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  root: { gap: spacing.s },
  trigger: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s,
    minHeight: 48,
    backgroundColor: th.surface,
    borderRadius: th.radius.control,
    borderWidth: 1,
    borderColor: th.border,
    paddingHorizontal: spacing.m,
    paddingVertical: spacing.s,
  },
  label: { flex: 1, fontFamily: th.font.semibold, fontSize: 14, color: th.text },
  cancel: { fontFamily: th.font.medium, fontSize: 13, color: th.brandOn },
  hint: { fontFamily: th.font.regular, fontSize: 13, color: th.textMuted, lineHeight: 18 },
});
