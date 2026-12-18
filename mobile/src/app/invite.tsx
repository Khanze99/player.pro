// Приглашение в клуб: админ или тренер отправляет инвайт на телефон/почту
// с преднастроенной ролью. Человек входит обычным OTP — инвайт применяется сам.

import { useRouter } from 'expo-router';
import { useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { useTranslation } from 'react-i18next';

import { ApiError } from '@/api/client';
import { useBranding } from '@/api/branding';
import { useCreateInvite, useMe, useMyTeams } from '@/api/hooks';
import { invitationPayload, invitationRoles, invitationTeams, invitationTeamSelection, type InviteRole } from '@/api/invitations';
import { Button } from '@/components/Button';
import { Field } from '@/components/Field';
import { CloseIcon } from '@/components/Icons';
import { OptionChips } from '@/components/OptionChips';
import { Screen } from '@/components/Screen';
import { useToast } from '@/components/Toast';
import { MicroLabel, ScreenTitle } from '@/components/Typography';
import { spacing, type Theme, useStyles, useTheme } from '@/theme';


export default function Invite() {
  const th = useTheme();
  const styles = useStyles(makeStyles);
  const { t } = useTranslation();
  const router = useRouter();
  const toast = useToast((s) => s.show);
  const branding = useBranding();
  const me = useMe();
  const roles = invitationRoles(me.data);
  const canInvite = roles.length > 0;
  const teams = useMyTeams(canInvite);
  const createInvite = useCreateInvite();

  const [identifier, setIdentifier] = useState('');
  const [name, setName] = useState('');
  const [role, setRole] = useState<InviteRole>('player');
  const [selectedTeamIds, setSelectedTeamIds] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const needsTeam = role !== 'admin';
  const isStaff = role !== 'player' && role !== 'admin';
  const orgTeams = invitationTeams(me.data, teams.data ?? []);
  const activeTeamIds = invitationTeamSelection(role, selectedTeamIds, orgTeams.map((team) => team.id));
  const noTeams = needsTeam && teams.isSuccess && orgTeams.length === 0;
  const canSend = canInvite && roles.includes(role) && !me.isError && identifier.trim().length >= 3
    && !createInvite.isPending
    && (!needsTeam || (teams.isSuccess && activeTeamIds.length > 0 && activeTeamIds.length <= 100));

  const submit = () => {
    setError(null);
    if (!canSend) return;
    createInvite.mutate(
      invitationPayload(role, activeTeamIds, { identifier, name }),
      {
        onSuccess: () => {
          toast(t('invite.sent'));
          setIdentifier('');
          setName('');
        },
        onError: (e) => setError(e instanceof ApiError ? e.detail : t('common.retry')),
      },
    );
  };

  if (me.isPending || me.isError || !canInvite) {
    return (
      <Screen edges={['top', 'bottom']}>
        <View style={styles.content}>
          <Text style={styles.orgHint}>
            {me.isPending ? t('invite.loading') : me.isError ? t('common.retry') : t('invite.forbidden')}
          </Text>
          {me.isError ? <Button title={t('common.retry')} onPress={() => void me.refetch()} /> : null}
          <Button title={t('common.cancel')} onPress={() => router.back()} />
        </View>
      </Screen>
    );
  }

  return (
    <Screen edges={['top', 'bottom']}>
      <KeyboardAvoidingView
        style={styles.flex}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
          <View style={styles.header}>
            <ScreenTitle>{t('invite.title')}</ScreenTitle>
            <Pressable
              onPress={() => router.back()}
              hitSlop={8}
              accessibilityRole="button"
              accessibilityLabel={t('common.cancel')}
              style={styles.close}
            >
              <CloseIcon color={th.textMuted} />
            </Pressable>
          </View>
          {branding.data?.org_name ? (
            <Text style={styles.orgHint}>{t('invite.orgHint', { org: branding.data.org_name })}</Text>
          ) : null}

          <Field
            label={t('invite.identifierLabel')}
            value={identifier}
            onChangeText={setIdentifier}
            autoCapitalize="none"
            keyboardType="email-address"
            autoFocus
          />
          <Field
            label={t('invite.nameLabel')}
            value={name}
            onChangeText={setName}
            placeholder={t('invite.namePlaceholder')}
          />

          <View style={styles.section}>
            <MicroLabel>{t('invite.roleLabel')}</MicroLabel>
            <OptionChips
              options={roles}
              value={role}
              onSelect={(v) => {
                if (!v || !roles.includes(v)) return;
                if (v === 'player' && selectedTeamIds !== null) setSelectedTeamIds(selectedTeamIds.slice(0, 1));
                setRole(v);
              }}
              labelFor={(v) => t(`invite.roles.${v}`)}
            />
            {role === 'fitness_coach' && <Text style={styles.hint}>{t('invite.coachAccess')}</Text>}
            {(role === 'rehab_specialist' || role === 'masseur') && (
              <Text style={styles.hint}>{t('invite.medicalAccess')}</Text>
            )}
          </View>

          {isStaff && orgTeams.length > 0 ? (
            <View style={styles.section}>
              <MicroLabel>{t('invite.teamsLabel', { count: activeTeamIds.length })}</MicroLabel>
              <Text style={styles.hint}>{t('invite.teamsHint')}</Text>
              {orgTeams.map((team) => {
                const selected = activeTeamIds.includes(team.id);
                return (
                  <Pressable
                    key={team.id}
                    accessibilityRole="checkbox"
                    accessibilityState={{ checked: selected }}
                    accessibilityLabel={team.name}
                    style={[styles.teamOption, selected && styles.teamOptionSelected]}
                    onPress={() => setSelectedTeamIds(selected
                      ? activeTeamIds.filter((id) => id !== team.id)
                      : [...activeTeamIds, team.id])}
                  >
                    <View style={[styles.checkbox, selected && styles.checkboxSelected]}>
                      <Text style={styles.checkmark}>{selected ? '✓' : ''}</Text>
                    </View>
                    <Text style={styles.teamName}>{team.name}</Text>
                  </Pressable>
                );
              })}
              {activeTeamIds.length === 0 ? <Text style={styles.error}>{t('invite.selectTeam')}</Text> : null}
              {activeTeamIds.length > 100 ? <Text style={styles.error}>{t('invite.tooManyTeams')}</Text> : null}
            </View>
          ) : null}
          {role === 'player' && orgTeams.length > 0 ? (
            <View style={styles.section}>
              <MicroLabel>{t('invite.teamLabel')}</MicroLabel>
              <OptionChips
                options={orgTeams.map((team) => team.id)}
                value={activeTeamIds[0] ?? null}
                onSelect={(v) => v && setSelectedTeamIds([v])}
                labelFor={(id) => orgTeams.find((team) => team.id === id)?.name ?? ''}
              />
            </View>
          ) : null}
          {needsTeam && teams.isPending ? <Text style={styles.hint}>{t('invite.loading')}</Text> : null}
          {needsTeam && teams.isError ? (
            <View style={styles.section}>
              <Text style={styles.error}>{t('invite.teamsError')}</Text>
              <Button title={t('common.retry')} onPress={() => void teams.refetch()} />
            </View>
          ) : null}

          {noTeams ? <Text style={styles.error}>{t(me.data?.global_role === 'admin' ? 'invite.noTeams' : 'invite.noManagedTeams')}</Text> : null}
          {error ? <Text style={styles.error}>{error}</Text> : null}
        </ScrollView>
        <View style={styles.footer}>
          <Button
            title={t('invite.send')}
            onPress={submit}
            disabled={!canSend}
            loading={createInvite.isPending}
          />
        </View>
      </KeyboardAvoidingView>
    </Screen>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  flex: { flex: 1 },
  content: { padding: spacing.screen, gap: spacing.l },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: spacing.s,
  },
  close: { padding: spacing.xs },
  orgHint: { fontFamily: th.font.medium, fontSize: 14, color: th.textMuted, marginTop: -spacing.s },
  hint: { fontFamily: th.font.regular, fontSize: 13, lineHeight: 19, color: th.textMuted },
  teamOption: { flexDirection: 'row', alignItems: 'center', gap: spacing.m, padding: spacing.m, borderRadius: th.radius.control, borderWidth: 1, borderColor: th.border, backgroundColor: th.surface, minHeight: 52 },
  teamOptionSelected: { borderColor: th.brandOn, backgroundColor: th.surface2 },
  checkbox: { width: 24, height: 24, borderRadius: 6, borderWidth: 1, borderColor: th.borderBright, alignItems: 'center', justifyContent: 'center' },
  checkboxSelected: { backgroundColor: th.brand, borderColor: th.brandOn },
  checkmark: { color: th.onBrand, fontSize: 17, fontFamily: th.font.bold },
  teamName: { flex: 1, fontFamily: th.font.semibold, fontSize: 15, color: th.text },
  section: { gap: spacing.s },
  error: { fontFamily: th.font.medium, fontSize: 13, color: th.risk },
  footer: { padding: spacing.screen },
});
