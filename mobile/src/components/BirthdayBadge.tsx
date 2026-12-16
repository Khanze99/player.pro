import { StyleSheet, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { CakeIcon } from '@/components/Icons';
import { type Theme, useStyles, useTheme } from '@/theme';

export function BirthdayBadge({ today = true }: { today?: boolean }) {
  const th = useTheme();
  const styles = useStyles(makeStyles);
  const { t } = useTranslation();
  return (
    <View
      style={styles.badge}
      accessible
      accessibilityRole="image"
      accessibilityLabel={t(today ? 'birthday.today' : 'birthday.onDate')}
    >
      <CakeIcon color={th.brandOn} size={16} />
    </View>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  badge: {
    width: 24, height: 24, borderRadius: 8, flexShrink: 0,
    alignItems: 'center', justifyContent: 'center',
    backgroundColor: `${th.brandOn}18`, borderColor: `${th.brandOn}40`, borderWidth: 1,
  },
});
