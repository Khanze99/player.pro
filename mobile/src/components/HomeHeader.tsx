import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { spacing, type Theme, useStyles } from '@/theme';
import { NotificationBell } from './NotificationBell';
import { TeamBadge } from './TeamBadge';
import { ScreenTitle } from './Typography';

export function HomeHeader({ title }: { title: string }) {
  const styles = useStyles(makeStyles);
  const { i18n } = useTranslation();
  const date = new Date()
    .toLocaleDateString(i18n.language, { weekday: 'long', day: 'numeric', month: 'long' })
    .toUpperCase();

  // Длина приветствия не должна влиять на место для названия команды.
  return (
    <View>
      <View style={styles.row}>
        <Text style={styles.date}>{date}</Text>
        <View style={styles.actions}>
          <TeamBadge inline />
          <NotificationBell />
        </View>
      </View>
      <ScreenTitle>{title}</ScreenTitle>
    </View>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.s, marginTop: -spacing.s },
  date: {
    flex: 1,
    minWidth: 0,
    fontFamily: th.font.semibold,
    fontSize: 11,
    color: th.textMuted,
    letterSpacing: 1,
  },
  actions: { flexDirection: 'row', alignItems: 'center', gap: spacing.s, maxWidth: '60%' },
});
