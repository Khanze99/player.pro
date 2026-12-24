import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { useMyTeams, useSaveDailyComment, useSquadStatus } from '@/api/hooks';
import type { DailyComment } from '@/api/types';
import { activeTeamStore } from '@/auth/activeTeam';
import { spacing, type Theme, useStyles, useTheme } from '@/theme';

function useCommentAuthor() {
  const { t } = useTranslation();
  return ({ author, author_role, mine }: DailyComment) => {
    const role = author_role && t(`profile.teamRole.${author_role}` as const);
    if (author && role) return `${author} - ${role}`;
    return author || role || (mine ? t('dailyComments.me') : t('dailyComments.staff'));
  };
}

export function CommentPreview({ comments }: { comments?: DailyComment[] | null }) {
  const styles = useStyles(makeStyles);
  const commentAuthor = useCommentAuthor();
  if (!comments?.length) return null;
  return (
    <View style={styles.list}>
      {comments.map((c, i) => (
        <Text key={i} style={styles.note} numberOfLines={2}>
          <Text style={styles.author}>{commentAuthor(c)}</Text> · {c.text}
        </Text>
      ))}
    </View>
  );
}

export function DailyComments({ athleteId }: { athleteId: string }) {
  const teams = useMyTeams();
  const teamId = activeTeamStore(s => s.activeTeamId) ?? teams.data?.[0]?.id;
  const { data } = useSquadStatus(teamId);
  const comments = data?.players.find(p => p.athlete_id === athleteId)?.daily_comments;
  if (!data || !comments) return null;
  return (
    <Editor key={`${data.team_id}-${athleteId}-${data.date}`} teamId={data.team_id}
      day={data.date} athleteId={athleteId} comments={comments} />
  );
}

type Props = { teamId: string; athleteId: string; day: string; comments: DailyComment[] };

function Editor({ teamId, athleteId, day, comments }: Props) {
  const th = useTheme();
  const styles = useStyles(makeStyles);
  const { t, i18n } = useTranslation();
  const commentAuthor = useCommentAuthor();
  const mine = comments.find(c => c.mine)?.text ?? '';
  const [draft, setDraft] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const mutation = useSaveDailyComment(teamId, athleteId, day);
  const label = new Date(day + 'T12:00:00').toLocaleDateString(i18n.language);
  function close() {
    setDraft(null);
    setDeleting(false);
    mutation.reset();
  }
  function action(title: string, press: () => void, color = th.brandOn, disabled = false) {
    return (
      <Pressable accessibilityRole="button" disabled={disabled || mutation.isPending} onPress={press}>
        <Text style={[styles.action, { color, opacity: disabled || mutation.isPending ? 0.45 : 1 }]}>{title}</Text>
      </Pressable>
    );
  }
  return (
    <View style={styles.card}>
      <View style={styles.row}>
        <Text style={styles.title}>{t('dailyComments.title')} · {label}</Text>
        {draft === null && action(t(mine ? 'dailyComments.edit' : 'dailyComments.add'), () => setDraft(mine))}
      </View>
      {comments.map((c, i) => c.mine && draft !== null ? null : (
        <View key={i}>
          <Text style={styles.author}>{commentAuthor(c)}</Text>
          <Text style={styles.body}>{c.text}</Text>
        </View>
      ))}
      {draft !== null && (
        <>
          <TextInput multiline maxLength={500} editable={!mutation.isPending && !deleting}
            value={draft} onChangeText={setDraft} style={styles.input}
            placeholder={t('dailyComments.hint')} placeholderTextColor={th.textMuted} />
          <Text style={styles.author}>{deleting ? t('dailyComments.confirm') : `${draft.length}/500 · ${t('dailyComments.private')}`}</Text>
          <View style={styles.row}>
            {mine ? action(t('dailyComments.remove'), () => {
              if (deleting) mutation.mutate('', { onSuccess: close });
              else setDeleting(true);
            }, th.risk) : null}
            {action(t('common.cancel'), () => deleting ? setDeleting(false) : close(), th.textMuted)}
            {!deleting && action(t('common.save'), () => mutation.mutate(draft.trim(), { onSuccess: close }),
              th.brandOn, !draft.trim() || draft.trim() === mine)}
          </View>
          {mutation.isError && <Text style={{ color: th.risk }}>{t('dailyComments.error')}</Text>}
        </>
      )}
    </View>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  list: { marginTop: spacing.s, gap: spacing.s },
  note: { borderLeftWidth: 2, borderColor: th.brandOn, paddingLeft: spacing.s, color: th.text, fontSize: 13, lineHeight: 18 },
  author: { color: th.textMuted, fontFamily: th.font.medium, fontSize: 12 },
  body: { color: th.text, fontSize: 14, lineHeight: 20 },
  title: { color: th.text, fontFamily: th.font.semibold, fontSize: 14 },
  card: { backgroundColor: th.surface, borderRadius: th.radius.card, borderWidth: 1, borderColor: th.border,
    padding: spacing.m, gap: spacing.s },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.m, alignItems: 'center', justifyContent: 'space-between' },
  action: { fontFamily: th.font.semibold, fontSize: 14, paddingVertical: spacing.s },
  input: { borderWidth: 1, borderColor: th.border, padding: spacing.m, minHeight: 84, fontSize: 16,
    color: th.text, textAlignVertical: 'top' },
});
