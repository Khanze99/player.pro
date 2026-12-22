// Выбор одного варианта из набора чипов (тип травмы/недомогания). Повторный тап снимает выбор.

import { Pressable, StyleSheet, Text, View } from 'react-native';

import { spacing, type Theme, useStyles } from '../theme';

interface Props<T extends string> {
  options: readonly T[];
  value: T | null;
  onSelect: (value: T | null) => void;
  labelFor: (value: T) => string;
  /** Для короткого списка размещаем все варианты в одной строке, текст можно переносить. */
  singleRow?: boolean;
}

export function OptionChips<T extends string>({ options, value, onSelect, labelFor, singleRow }: Props<T>) {
  const styles = useStyles(makeStyles);
  return (
    <View style={[styles.row, singleRow && styles.singleRow]}>
      {options.map((opt) => {
        const active = value === opt;
        return (
          <Pressable
            key={opt}
            accessibilityRole="button"
            accessibilityState={{ selected: active }}
            onPress={() => onSelect(active ? null : opt)}
            style={[styles.chip, singleRow && styles.flexChip, active && styles.chipActive]}
          >
            <Text style={[styles.text, singleRow && styles.centered, active && styles.textActive]}>{labelFor(opt)}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s },
  singleRow: { flexWrap: 'nowrap', gap: spacing.xs },
  flexChip: { flexGrow: 1, flexShrink: 1, minWidth: '22%', minHeight: 48, paddingHorizontal: spacing.xs },
  centered: { textAlign: 'center', fontSize: 13 },
  chip: {
    paddingHorizontal: spacing.m,
    paddingVertical: spacing.s,
    borderRadius: th.radius.chip,
    backgroundColor: th.surface2,
    borderWidth: 1,
    borderColor: th.border,
    minHeight: 40,
    justifyContent: 'center',
  },
  chipActive: { backgroundColor: th.brand, borderColor: th.brandOn },
  text: { fontFamily: th.font.medium, fontSize: 14, color: th.textMuted },
  textActive: { color: th.onBrand },
});

interface MultiProps<T extends string> {
  options: readonly T[];
  values: readonly T[];
  onToggle: (value: T) => void;
  labelFor: (value: T) => string;
}

/** Тот же вид, но выбрать можно несколько (кому назначены упражнения). */
export function MultiOptionChips<T extends string>({ options, values, onToggle, labelFor }: MultiProps<T>) {
  const styles = useStyles(makeStyles);
  return (
    <View style={styles.row}>
      {options.map((opt) => {
        const active = values.includes(opt);
        return (
          <Pressable
            key={opt}
            accessibilityRole="checkbox"
            accessibilityState={{ checked: active }}
            onPress={() => onToggle(opt)}
            style={[styles.chip, active && styles.chipActive]}
          >
            <Text style={[styles.text, active && styles.textActive]}>{labelFor(opt)}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}
