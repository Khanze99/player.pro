import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { ApiError } from '@/api/client';
import { type IncomingInvitation, useDecideInvitation, useIncomingInvitations } from '@/api/incomingInvitations';
import { Button } from '@/components/Button';
import { confirmAction } from '@/components/confirm';
import { CloseIcon } from '@/components/Icons';
import { OutlineButton } from '@/components/OutlineButton';
import { RefreshableScroll } from '@/components/PullToRefresh';
import { Screen } from '@/components/Screen';
import { useToast } from '@/components/Toast';
import { MicroLabel, ScreenTitle } from '@/components/Typography';
import { spacing, type Theme, useStyles, useTheme } from '@/theme';

export default function Invitations() {
  const th = useTheme();
  const styles = useStyles(makeStyles);
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const toast = useToast((state) => state.show);
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const inbox = useIncomingInvitations(page);
  const decision = useDecideInvitation();
  const { refetch } = inbox;

  useFocusEffect(useCallback(() => { void refetch(); }, [refetch]));

  const decide = (item: IncomingInvitation, action: 'accept' | 'decline') => {
    if (decision.isPending || (action === 'accept' && !item.can_accept)) return;
    const submit = () => {
      setError(null);
      decision.mutate({ id: item.id, action }, {
        onSuccess: () => toast(t(action === 'accept' ? 'incomingInvites.accepted' : 'incomingInvites.declined')),
        onError: (cause) => setError(cause instanceof ApiError ? cause.detail : t('common.retry')),
      });
    };
    if (action === 'accept') {
      confirmAction({
        title: t('incomingInvites.accept'),
        message: t(item.global_role === 'player' ? 'incomingInvites.confirmPlayer' : 'incomingInvites.confirmStaff', {
          organization: item.organization.name,
        }),
        confirmLabel: t('incomingInvites.accept'), cancelLabel: t('common.cancel'), onConfirm: submit,
      });
    } else {
      submit();
    }
  };

  return (
    <Screen edges={['top', 'bottom']}>
      <View style={styles.header}>
        <ScreenTitle>{t('incomingInvites.title')}</ScreenTitle>
        <Pressable onPress={() => router.back()} accessibilityRole="button" accessibilityLabel={t('common.back')} hitSlop={10}>
          <CloseIcon color={th.textMuted} />
        </Pressable>
      </View>
      <RefreshableScroll refreshing={inbox.isRefetching} onRefresh={() => { void inbox.refetch(); }} contentContainerStyle={styles.content}>
        <Text style={styles.intro}>{t('incomingInvites.intro')}</Text>
        {error ? <Text accessibilityRole="alert" style={styles.error}>{error}</Text> : null}
        {inbox.isPending ? <ActivityIndicator color={th.brandOn} /> : null}
        {inbox.isError ? (
          <View style={styles.empty}>
            <Text style={styles.body}>{t('incomingInvites.loadError')}</Text>
            <Button title={t('common.retry')} onPress={() => { void inbox.refetch(); }} />
          </View>
        ) : null}
        {inbox.isSuccess && inbox.data.items.length === 0 ? (
          <View style={styles.empty}>
            <Text style={styles.emptyTitle}>{t('incomingInvites.empty')}</Text>
            <Text style={styles.body}>{t('incomingInvites.emptyHint')}</Text>
          </View>
        ) : null}
        {!inbox.isError && inbox.data?.items.map((item) => {
          const role = item.team_role === 'athlete' ? 'player' : item.team_role ?? item.global_role;
          const busy = decision.isPending && decision.variables?.id === item.id;
          return (
            <View key={item.id} style={styles.card}>
              <View style={styles.cardHeader}>
                <MicroLabel>{t('incomingInvites.teamInvitation')}</MicroLabel>
                <Text style={styles.role}>{t(`invite.roles.${role}`)}</Text>
              </View>
              <View style={styles.cardBody}>
                <Text style={styles.organization}>{item.organization.name}</Text>
                <Text style={styles.body}>{t('incomingInvites.from', { name: item.invited_by.name || t('incomingInvites.unknownSender') })}</Text>
                <View style={styles.teams}>
                  {item.teams.map((team) => <Text key={team.id} style={styles.team}>{team.name}</Text>)}
                  {item.global_role === 'admin' ? <Text style={styles.team}>{t('incomingInvites.organizationRole')}</Text> : null}
                </View>
                <Text style={styles.date}>{t('incomingInvites.expires', {
                  date: new Date(item.expires_at).toLocaleString(i18n.language, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }),
                })}</Text>
                {!item.can_accept ? <Text style={styles.error}>{t('incomingInvites.unavailable')}</Text> : null}
                <Button title={t('incomingInvites.accept')} loading={busy && decision.variables?.action === 'accept'} disabled={!item.can_accept || decision.isPending}
                  onPress={() => decide(item, 'accept')} />
                <OutlineButton title={t('incomingInvites.decline')} tone="risk" disabled={decision.isPending} onPress={() => decide(item, 'decline')} />
              </View>
            </View>
          );
        })}
        {inbox.data && (page > 1 || page * inbox.data.size < inbox.data.total) ? (
          <View style={styles.pagination}>
            <OutlineButton title={t('incomingInvites.previous')} disabled={page === 1 || decision.isPending} onPress={() => setPage(page - 1)} />
            <Text style={styles.body}>{page}</Text>
            <OutlineButton title={t('incomingInvites.next')} disabled={page * inbox.data.size >= inbox.data.total || decision.isPending} onPress={() => setPage(page + 1)} />
          </View>
        ) : null}
      </RefreshableScroll>
    </Screen>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: spacing.screen, gap: spacing.m },
  content: { paddingHorizontal: spacing.screen, paddingBottom: spacing.xl, gap: spacing.l },
  intro: { fontFamily: th.font.regular, color: th.textMuted, fontSize: 14, lineHeight: 21 },
  card: { backgroundColor: th.surface, borderRadius: th.radius.card, borderWidth: 1, borderColor: th.border, overflow: 'hidden' },
  cardHeader: { backgroundColor: th.surface2, padding: spacing.m, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: spacing.s, borderTopWidth: 3, borderTopColor: th.brandOn },
  cardBody: { padding: spacing.l, gap: spacing.m },
  organization: { fontFamily: th.font.bold, color: th.text, fontSize: 23 },
  role: { fontFamily: th.font.semibold, color: th.brandOn, fontSize: 13 },
  body: { fontFamily: th.font.regular, color: th.textMuted, fontSize: 14, lineHeight: 21 },
  teams: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s },
  team: { color: th.text, backgroundColor: th.surface2, borderWidth: 1, borderColor: th.border, borderRadius: th.radius.control, paddingVertical: spacing.s, paddingHorizontal: spacing.m, fontFamily: th.font.medium, fontSize: 13 },
  date: { fontFamily: th.font.regular, fontSize: 12, color: th.textMuted },
  error: { fontFamily: th.font.medium, color: th.risk, fontSize: 13, lineHeight: 20 },
  empty: { paddingVertical: spacing.xl, gap: spacing.m },
  emptyTitle: { fontFamily: th.font.semibold, color: th.text, fontSize: 20 },
  pagination: { flexDirection: 'row', alignItems: 'center', gap: spacing.m },
});
