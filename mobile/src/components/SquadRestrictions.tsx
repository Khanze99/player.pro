import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import type { SquadPlayer } from '@/api/types';
import { spacing, type Theme, useStyles, useTheme } from '@/theme';

export function hasSquadRestrictions(player: SquadPlayer) {
  return (player.availability === 'modified' || player.availability === 'unavailable')
    && !!player.restrictions?.length;
}

export function SquadRestrictions({ player }: { player: SquadPlayer }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const styles = useStyles(makeStyles);
  if (!hasSquadRestrictions(player)) return null;

  return <View style={styles.lines}>
    {player.restrictions?.map(({ direction, status, comment }) => {
      const color = status === 'modified' ? theme.caution : theme.risk;
      const code = direction === 'medical' ? player.icd10_code : null;
      const source = t(`availabilityEditor.${direction}`);
      const label = t(`coach.availability.${status}`);
      const reason = comment?.trim().replace(/\s+/g, ' ');
      return <View key={direction} style={styles.line}>
        <Text style={[styles.source, { color, backgroundColor: `${color}1A` }]}
          accessibilityLabel={[source, label, code].filter(Boolean).join(', ')}>
          {source}{code ? ` · ${code}` : ''}
        </Text>
        {(reason || !code) && <Text style={styles.comment} numberOfLines={2} ellipsizeMode="tail">{reason || label}</Text>}
      </View>;
    })}
  </View>;
}

const makeStyles = (theme: Theme) => StyleSheet.create({
  lines: { gap: spacing.xs, marginTop: spacing.s },
  line: { flexDirection: 'row', alignItems: 'center', gap: spacing.s },
  source: {
    fontFamily: theme.font.semibold, fontSize: 11, lineHeight: 16,
    paddingHorizontal: 6, paddingVertical: 2, borderRadius: 4, overflow: 'hidden',
  },
  comment: { flex: 1, minWidth: 0, fontFamily: theme.font.regular, fontSize: 12, lineHeight: 17, color: theme.text },
});
