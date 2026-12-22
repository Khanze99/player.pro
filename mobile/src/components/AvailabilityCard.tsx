import { randomUUID } from 'expo-crypto';
import { useRef, useState, type ComponentRef } from 'react';
import { KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { useAvailabilityNotes, useAvailabilityState, useChangeAvailability, useInjuryCodes } from '@/api/availability';
import { displayDay, injuryDraft, injuryFields, maskDay, parseDay, parseInjuryDates } from '@/api/availabilityDates';
import { ApiError } from '@/api/client';
import type { AvailabilityDirection, AvailabilityState, AvailabilityStatus, InjuryCode } from '@/api/availability-types';
import { findInjuryCodes } from '@/api/injuryCodes';
import { Button } from '@/components/Button';
import { CalendarIcon, EditIcon, PlusIcon, UserIcon } from '@/components/Icons';
import { Screen } from '@/components/Screen';
import { spacing, type Theme, useStyles, useTheme } from '@/theme';


const statuses = ['full', 'modified', 'unavailable'] as const;
const marks = { full: '✓', modified: '!', unavailable: '−' } as const;
type AvailabilityDraft = ReturnType<typeof injuryDraft> & {
  status: AvailabilityStatus; day: string; comment: string; note: string;
};

function restrictionSource(state: AvailabilityState) {
  const medical = state.medical?.status === 'modified' || state.medical?.status === 'unavailable';
  const coaching = state.coaching?.status === 'modified' || state.coaching?.status === 'unavailable';
  if (medical && coaching) return 'restrictedByBoth';
  if (medical) return 'restrictedByMedical';
  if (coaching) return 'restrictedByCoaching';
  return null;
}

function statusColor(status: AvailabilityStatus | null | undefined, theme: Theme): string {
  if (status === 'full') return theme.good;
  if (status === 'modified') return theme.caution;
  if (status === 'unavailable') return theme.risk;
  return theme.low;
}

function StatusBadge({ status }: { status: AvailabilityStatus | null | undefined }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const styles = useStyles(makeStyles);
  const color = statusColor(status, theme);
  return <View style={[styles.badge, { backgroundColor: `${color}18` }]}>
    <Text accessible={false} style={[styles.mark, { color, borderColor: color }]}>{status ? marks[status] : '−'}</Text>
    <Text style={[styles.badgeText, { color }]}>{t(`availabilityEditor.${status ?? 'unknown'}`)}</Text>
  </View>;
}

export function AvailabilityCard({ athleteId }: { athleteId: string }) {
  const { t } = useTranslation();
  const styles = useStyles(makeStyles);
  const theme = useTheme();
  const state = useAvailabilityState(athleteId);
  const [editing, setEditing] = useState<AvailabilityDirection | null>(null);
  const [notice, setNotice] = useState('');
  const data = state.data;
  const restriction = data ? restrictionSource(data) : null;
  return <View style={styles.card}>
    <View style={styles.cardHead}>
      <Text style={styles.cardHeadText}>{t('availabilityEditor.title')}</Text>
    </View>
    <View style={styles.cardBody}>
    {data && !state.isError && <StatusBadge status={data.status} />}
    {state.isPending && <Text style={styles.text}>{t('common.loading')}</Text>}
    {state.isError && <>
      <Text accessibilityRole="alert" style={styles.error}>{t('common.error')}</Text>
      <Action title={t('common.retry')} onPress={() => void state.refetch()} />
    </>}
    {data && !state.isError && <>
      {data.status !== 'full' && restriction && <Text style={styles.hint}>{t(`availabilityEditor.${restriction}`)}</Text>}
      {(['medical', 'coaching'] as const).map(direction => {
        const current = data[direction];
        if (!current || current.status === 'full') return null;
        const change = data.can_view_details && state.isFetchedAfterMount ? current.change : null;
        const comment = change?.comment?.trim();
        const author = change?.actor_name;
        return <View key={direction} style={[styles.restriction, { borderLeftColor: statusColor(current.status, theme) }]}>
          <Text style={styles.hint}>
            <Text style={styles.fieldTitle}>{t(`availabilityEditor.${direction}`)}</Text>
            {author && author !== '—' ? ` · ${author}` : ''} · {t('availabilityEditor.since', { date: displayDay(current.effective_from) })}
          </Text>
          {!!comment && <Text style={styles.text}>{comment}</Text>}
        </View>;
      })}
      {data.can_view_details && injuryFields.map(field => {
        const value = data.medical?.change?.[field];
        return value ? <Text key={field} style={styles.text}>
          {t(`availabilityEditor.${field}`)} · {displayDay(value)}
        </Text> : null;
      })}
      {data.editable_directions.length > 0 && <Action title={t('availabilityEditor.editStatus')} onPress={() => { setEditing(data.editable_directions[0]); setNotice(''); }} />}
      {!!notice && <Text accessibilityRole="alert" style={styles.notice}>{notice}</Text>}
      {editing && <EditForm state={data} current={state} direction={editing} onDirectionChange={setEditing} onClose={() => setEditing(null)} onSaved={saved => {
        setEditing(null);
        setNotice(t('availabilityEditor.saved', { status: t(`availabilityEditor.${saved.status ?? 'unknown'}`) }));
      }} />}
    </>}
    </View>
  </View>;
}

function Action({ title, onPress, disabled, secondary = false }: { title: string; onPress: () => void; disabled?: boolean; secondary?: boolean }) {
  const styles = useStyles(makeStyles);
  return <Pressable
    accessibilityRole="button"
    accessibilityState={{ disabled: !!disabled }}
    disabled={disabled}
    onPress={onPress}
    style={({ pressed }) => [styles.action, secondary ? styles.secondaryAction : styles.primaryAction, disabled && styles.disabled, pressed && !disabled && { opacity: 0.8 }]}
  >
    <Text style={[styles.actionText, secondary ? styles.secondaryText : styles.primaryText]}>{title}</Text>
  </Pressable>;
}

function StatusOptions({ value, onChange, disabled }: { value: AvailabilityStatus; onChange: (status: AvailabilityStatus) => void; disabled: boolean }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const styles = useStyles(makeStyles);
  return <View accessibilityRole="radiogroup" accessibilityLabel={t('availabilityEditor.status')} style={styles.options}>
    {statuses.map(status => {
      const selected = value === status;
      const color = statusColor(status, theme);
      return <Pressable
        key={status}
        accessibilityRole="radio"
        accessibilityState={{ checked: selected, disabled }}
        disabled={disabled}
        onPress={() => onChange(status)}
        style={({ pressed }) => [styles.option, selected && { borderColor: color, backgroundColor: `${color}18` }, disabled && styles.disabled, pressed && !disabled && { opacity: 0.8 }]}
      >
        <Text accessible={false} style={[styles.optionMark, { borderColor: color, color }]}>{marks[status]}</Text>
        <View style={styles.optionContent}>
          <Text style={[styles.optionTitle, { color }]}>{t(`availabilityEditor.${status}`)}</Text>
          <Text style={styles.hint}>{t(`availabilityEditor.${status}Hint`)}</Text>
        </View>
        <View style={[styles.radio, selected && { borderColor: color }]}>{selected && <View style={[styles.radioDot, { backgroundColor: color }]} />}</View>
      </Pressable>;
    })}
  </View>;
}

function DateRow({ label, value, onChange, disabled, required }: {
  label: string; value: string; onChange: (day: string) => void; disabled: boolean; required?: boolean;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const styles = useStyles(makeStyles);
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const [focused, setFocused] = useState(false);
  return <Pressable accessible={false} disabled={disabled} onPress={() => input.current?.focus()}
    style={[styles.line, focused && styles.focused]}>
    <Text style={styles.rowLabel}>{label}{required && <Text style={styles.accent}> *</Text>}</Text>
    <TextInput ref={input} accessibilityLabel={label} value={value} onChangeText={text => onChange(maskDay(text))}
      onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} editable={!disabled}
      style={styles.dateValue} inputMode="numeric" selectTextOnFocus maxLength={10}
      placeholder={t('availabilityEditor.dateFormat')} placeholderTextColor={theme.textMuted} />
    <CalendarIcon size={16} color={focused ? theme.brandOn : theme.textMuted} />
  </Pressable>;
}

function NoteField({ label, value, onChange, placeholder, disabled, maxLength }: {
  label: string; value: string; onChange: (text: string) => void; placeholder: string; disabled: boolean; maxLength: number;
}) {
  const styles = useStyles(makeStyles);
  const theme = useTheme();
  const [focused, setFocused] = useState(false);
  return <View style={[styles.noteField, focused && styles.focused]}>
    <Text style={styles.rowLabel}>{label}</Text>
    <TextInput accessibilityLabel={label} value={value} onChangeText={onChange} placeholder={placeholder}
      placeholderTextColor={theme.textMuted} multiline maxLength={maxLength} editable={!disabled}
      onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} style={styles.multiline} />
  </View>;
}

function EditForm({ state, current, direction, onDirectionChange, onClose, onSaved }: { state: AvailabilityState; current: ReturnType<typeof useAvailabilityState>; direction: AvailabilityDirection; onDirectionChange: (direction: AvailabilityDirection) => void; onClose: () => void; onSaved: (state: AvailabilityState) => void }) {
  const { t } = useTranslation();
  const styles = useStyles(makeStyles);
  const theme = useTheme();
  const mutation = useChangeAvailability();
  const [version, setVersion] = useState(state.version);
  const [conflict, setConflict] = useState(false);
  const [drafts, setDrafts] = useState<Record<AvailabilityDirection, AvailabilityDraft>>(() => ({
    medical: { status: state.medical?.status ?? 'full', day: displayDay(state.today), comment: '', note: '', ...injuryDraft(state.medical?.change) },
    coaching: { status: state.coaching?.status ?? 'full', day: displayDay(state.today), comment: '', note: '', ...injuryDraft() },
  }));
  const { status, day, comment, note } = drafts[direction];
  const showDiagnosis = direction === 'medical' && state.can_write_diagnosis;
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(8);
  const [diagnosis, setDiagnosis] = useState<InjuryCode | null>(null);
  const [editingCode, setEditingCode] = useState(false);
  function selectDiagnosis(item: InjuryCode | null) {
    setDiagnosis(item);
    setEditingCode(false);
    setQuery('');
    setLimit(8);
    setError('');
  }
  const codes = useInjuryCodes(showDiagnosis && query.trim().length >= 2);
  const matches = findInjuryCodes(codes.data ?? [], query);
  const notes = useAvailabilityNotes(state.athlete_id, 1, showDiagnosis && !!state.medical?.change);
  const currentNote = notes.data?.current;
  const previous = !notes.isError && currentNote && currentNote.change_id === state.medical?.change?.id
    ? currentNote.icd10 : null;
  const showDates = direction === 'medical' && status !== 'full';
  const date = parseDay(day);
  const lastChange = state[direction]?.change;
  const updateDraft = (patch: Partial<AvailabilityDraft>) => setDrafts(previous => ({ ...previous, [direction]: { ...previous[direction], ...patch } }));
  const otherDirection = direction === 'medical' ? 'coaching' : 'medical';
  const otherRestricted = state[otherDirection]?.status === 'modified' || state[otherDirection]?.status === 'unavailable';
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const retry = useRef({ signature: '', id: '' });
  async function save() {
    setError('');
    setNotice('');
    if (mutation.isPending || conflict) return;
    if (!comment.trim()) { setError(t('availabilityEditor.required')); return; }
    if (showDiagnosis && query.trim()) { setError(t('availabilityEditor.pickCode')); return; }
    if (!date || date > state.today) {
      setError(t('availabilityEditor.invalidStatusDay', { end: displayDay(state.today) })); return;
    }
    if (status === 'full' && state.start_date && date < state.start_date) {
      setError(t('availabilityEditor.invalidDate', { start: displayDay(state.start_date), end: displayDay(state.today) })); return;
    }
    const parsed = showDates ? parseInjuryDates(drafts[direction], state.today) : null;
    if (parsed?.error) {
      setError(t(`availabilityEditor.${parsed.error}`, { field: t(`availabilityEditor.${parsed.field}`) }));
      return;
    }
    const payload = { athlete_id: state.athlete_id, direction, status, date, comment: comment.trim(),
      expected_version: version, ...parsed?.dates, ...(showDiagnosis ? { medical_note: note.trim(), icd10_code: diagnosis?.code } : {}) };
    const signature = JSON.stringify(payload);
    if (retry.current.signature !== signature) retry.current = { signature, id: randomUUID() };
    try { const saved = await mutation.mutateAsync({ ...payload, request_id: retry.current.id }); onSaved(saved.state); }
    catch (err) {
      setConflict(err instanceof ApiError && err.status === 409);
      setError(err instanceof Error ? err.message : t('common.error'));
    }
  }
  return <Modal animationType="slide" presentationStyle="pageSheet" onRequestClose={() => { if (!mutation.isPending) onClose(); }}>
    <Screen edges={['top', 'bottom']}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.form}>
          <View style={styles.formHeader}>
            <Text style={styles.formTitle}>{t('availabilityEditor.edit', { direction: t(`availabilityEditor.${direction}`) })}</Text>
            <Text style={styles.hint}>{t('availabilityEditor.formHint')}</Text>
            <StatusBadge status={status} />
          </View>
          {state.editable_directions.length > 1 && <View style={styles.formSection}>
            <Text style={styles.fieldTitle}>{t('availabilityEditor.direction')}</Text>
            <View accessibilityRole="radiogroup" accessibilityLabel={t('availabilityEditor.direction')} style={styles.directionOptions}>
              {state.editable_directions.map(value => <Pressable
                key={value}
                accessibilityRole="radio"
                accessibilityState={{ checked: direction === value, disabled: mutation.isPending || conflict }}
                disabled={mutation.isPending || conflict}
                onPress={() => onDirectionChange(value)}
                style={[styles.directionOption, direction === value && styles.directionSelected, (mutation.isPending || conflict) && styles.disabled]}
              ><Text style={styles.secondaryText}>{t(`availabilityEditor.${value}`)}</Text></Pressable>)}
            </View>
          </View>}
          <View style={styles.formSection}>
            <Text style={styles.fieldTitle}>{t('availabilityEditor.status')}</Text>
            <StatusOptions value={status} onChange={value => updateDraft({ status: value })} disabled={mutation.isPending} />
          </View>
          {status === 'full' && otherRestricted && <Text style={styles.notice}>
            {t(`availabilityEditor.${otherDirection === 'medical' ? 'otherMedicalRemains' : 'otherCoachingRemains'}`)}
          </Text>}
          <View style={styles.protocol}>
            <View>
              <View style={styles.heading}>
                <CalendarIcon size={18} color={theme.brandOn} />
                <Text style={styles.headingText}>{t('availabilityEditor.dates')}</Text>
              </View>
              <DateRow label={t(status === 'full' ? 'availabilityEditor.date' : 'availabilityEditor.restrictedFrom')}
                value={day} onChange={value => updateDraft({ day: value })} disabled={mutation.isPending} required />
              {showDates && injuryFields.map(field => <DateRow key={field}
                label={t(field === 'expected_return_date' ? 'availabilityEditor.returnPlan' : `availabilityEditor.${field}`)}
                value={drafts[direction][field]} onChange={value => updateDraft({ [field]: value })} disabled={mutation.isPending} />)}
              {showDates && <Text style={[styles.hint, styles.dateHint]}>{t('availabilityEditor.datesHint')}</Text>}
              {date && lastChange && date < lastChange.date && <Text style={styles.notice}>
                {t('availabilityEditor.historyOnly', { date: displayDay(lastChange.date) })}
              </Text>}
              {status !== 'full' && date && state.start_date && date < state.start_date && <Text style={styles.hint}>
                {t('availabilityEditor.trackingSince', { date: displayDay(state.start_date) })}
              </Text>}
            </View>
            {showDiagnosis && <>
              <View>
                <View style={styles.heading}>
                  <PlusIcon size={19} color={theme.brandOn} />
                  <Text style={styles.headingText}>{t('availabilityEditor.icd10')}</Text>
                </View>
                {diagnosis && !editingCode ? (
                  <Pressable accessibilityRole="button" disabled={mutation.isPending}
                    accessibilityLabel={`${t('availabilityEditor.editCode')}, ${diagnosis.code}, ${diagnosis.title}`}
                    onPress={() => setEditingCode(true)} style={styles.codeRow}>
                    <Text style={styles.code}>{diagnosis.code}</Text>
                    <Text style={styles.codeTitle}>{diagnosis.title}</Text>
                    <EditIcon color={theme.brandOn} size={17} />
                  </Pressable>
                ) : <>
                  <TextInput accessibilityLabel={t('availabilityEditor.icd10')} placeholder={t('availabilityEditor.codeSearch')}
                    placeholderTextColor={theme.textMuted} style={styles.search} autoFocus={editingCode}
                    value={query} onChangeText={value => { setQuery(value); setLimit(8); setError(''); }}
                    autoCorrect={false} autoCapitalize="characters" maxLength={100} editable={!mutation.isPending} />
                  {editingCode && <View style={styles.codeActions}>
                    <Pressable accessibilityRole="button" style={styles.link} disabled={mutation.isPending} onPress={() => selectDiagnosis(diagnosis)}>
                      <Text style={styles.accent}>{t('availabilityEditor.cancelCodeEdit')}</Text>
                    </Pressable>
                    <Pressable accessibilityRole="button" style={styles.link} disabled={mutation.isPending} onPress={() => selectDiagnosis(null)}>
                      <Text style={styles.hint}>{t('availabilityEditor.clearCode')}</Text>
                    </Pressable>
                  </View>}
                  {!query.trim() && !editingCode && previous && <Pressable accessibilityRole="button" style={styles.link}
                    disabled={mutation.isPending} onPress={() => selectDiagnosis(previous)}>
                    <Text style={styles.accent}>{t('availabilityEditor.useCode', { code: previous.code })}</Text>
                  </Pressable>}
                  {query.trim().length >= 2 && (codes.isError
                    ? <Action secondary title={t('common.retry')} onPress={() => void codes.refetch()} />
                    : codes.isPending ? <Text style={styles.hint}>{t('common.loading')}</Text>
                    : !matches.length ? <Text style={styles.hint}>{t('availabilityEditor.noCodes')}</Text>
                    : <>
                      {matches.slice(0, limit).map(item => <Pressable key={item.code} accessibilityRole="button"
                        disabled={mutation.isPending} style={styles.codeRow} onPress={() => selectDiagnosis(item)}>
                        <Text style={styles.code}>{item.code}</Text>
                        <Text style={styles.codeTitle}>{item.title}</Text>
                      </Pressable>)}
                      {matches.length > limit && <Action secondary disabled={mutation.isPending}
                        title={t('availabilityEditor.moreCodes')} onPress={() => setLimit(limit + 8)} />}
                    </>)}
                </>}
              </View>
              <NoteField label={t('availabilityEditor.diagnosis')} value={note} onChange={value => updateDraft({ note: value })}
                placeholder={t('availabilityEditor.diagnosisPlaceholder')} maxLength={2000} disabled={mutation.isPending} />
            </>}
            <NoteField label={t('availabilityEditor.comment')} value={comment} onChange={value => updateDraft({ comment: value })}
              placeholder={t('availabilityEditor.commentPlaceholder')} maxLength={1000} disabled={mutation.isPending} />
            <View style={styles.audience}>
              <UserIcon size={16} color={theme.textMuted} />
              <Text style={[styles.hint, styles.flex]}>{t('availabilityEditor.audience')}</Text>
            </View>
          </View>
          {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
          {!!notice && <Text accessibilityRole="alert" style={styles.notice}>{notice}</Text>}
          {conflict && <Action title={t('availabilityEditor.refresh')} secondary disabled={current.isFetching} onPress={() => {
            void current.refetch().then(result => {
              if (result.isError || !result.data) return;
              setVersion(result.data.version); setConflict(false); setError('');
              setNotice(t('availabilityEditor.refreshed'));
            });
          }} />}
        </ScrollView>
        <View style={styles.footer}>
          <Button title={t('availabilityEditor.save')} loading={mutation.isPending} disabled={conflict || !comment.trim() || !state.editable_directions.includes(direction)} onPress={() => void save()} />
          <Action title={t('common.cancel')} secondary disabled={mutation.isPending} onPress={onClose} />
        </View>
      </KeyboardAvoidingView>
    </Screen>
  </Modal>;
}

const makeStyles = (theme: Theme) => StyleSheet.create({
  flex: { flex: 1 },
  card: { backgroundColor: theme.surface, borderColor: theme.border, borderWidth: 1, borderRadius: theme.radius.card, overflow: 'hidden' },
  cardHead: { paddingHorizontal: spacing.xl, paddingTop: spacing.m, paddingBottom: spacing.s, backgroundColor: theme.surface2, borderBottomWidth: 2, borderBottomColor: theme.brandDark },
  cardHeadText: { fontFamily: theme.font.semibold, color: theme.text, fontSize: 14 },
  cardBody: { padding: spacing.xl, gap: spacing.m },
  restriction: { gap: spacing.xs, paddingLeft: spacing.m, borderLeftWidth: 2 },

  text: { fontFamily: theme.font.regular, color: theme.text, fontSize: 14, lineHeight: 22 },
  hint: { fontFamily: theme.font.regular, color: theme.textMuted, fontSize: 12, lineHeight: 18 },
  fieldTitle: { fontFamily: theme.font.semibold, color: theme.text, fontSize: 13 },
  badge: { flexDirection: 'row', alignItems: 'center', alignSelf: 'flex-start', gap: spacing.s, borderRadius: 10, paddingHorizontal: spacing.m, paddingVertical: spacing.s, maxWidth: '100%' },
  badgeText: { fontFamily: theme.font.semibold, fontSize: 12, flexShrink: 1 },
  mark: { fontFamily: theme.font.bold, fontSize: 12, lineHeight: 18, width: 20, height: 20, borderWidth: 1, borderRadius: 10, textAlign: 'center', overflow: 'hidden' },

  notice: { fontFamily: theme.font.regular, color: theme.text, backgroundColor: theme.surface2, padding: spacing.m, borderRadius: 10, borderLeftWidth: 3, borderLeftColor: theme.brandOn, fontSize: 13, lineHeight: 20 },
  error: { fontFamily: theme.font.regular, color: theme.risk, backgroundColor: `${theme.risk}15`, padding: spacing.m, borderRadius: 10, fontSize: 13, lineHeight: 20 },
  action: { minHeight: 48, paddingHorizontal: spacing.l, paddingVertical: spacing.m, borderRadius: theme.radius.control, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  primaryAction: { backgroundColor: theme.brand, borderColor: theme.brand },
  secondaryAction: { backgroundColor: theme.surface2, borderColor: theme.borderBright },
  actionText: { fontFamily: theme.font.semibold, fontSize: 14, textAlign: 'center' },
  primaryText: { color: theme.onBrand },
  secondaryText: { color: theme.text },
  disabled: { opacity: 0.45 },
  form: { padding: spacing.screen, gap: spacing.l },
  formHeader: { padding: spacing.l, backgroundColor: theme.surface2, borderWidth: 1, borderColor: theme.brandOn, borderRadius: theme.radius.card, gap: spacing.m },
  formTitle: { fontFamily: theme.font.semibold, color: theme.text, fontSize: 21 },
  formSection: { backgroundColor: theme.surface, borderWidth: 1, borderColor: theme.border, borderRadius: theme.radius.card, padding: spacing.l, gap: spacing.l },
  directionOptions: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s },
  directionOption: { minHeight: 44, paddingHorizontal: spacing.l, paddingVertical: spacing.m, borderWidth: 1, borderColor: theme.border, borderRadius: theme.radius.control, backgroundColor: theme.surface2 },
  directionSelected: { borderColor: theme.brandOn },
  options: { gap: spacing.s },
  option: { flexDirection: 'row', alignItems: 'center', gap: spacing.m, padding: spacing.m, minHeight: 78, borderWidth: 2, borderColor: theme.border, borderRadius: theme.radius.control, backgroundColor: theme.surface2 },
  optionContent: { flex: 1, gap: spacing.xs },
  optionTitle: { fontFamily: theme.font.semibold, fontSize: 14 },
  optionMark: { width: 28, height: 28, lineHeight: 25, textAlign: 'center', borderWidth: 1.5, borderRadius: 14, fontFamily: theme.font.bold, fontSize: 16, overflow: 'hidden' },
  radio: { width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: theme.textMuted, alignItems: 'center', justifyContent: 'center' },
  radioDot: { width: 10, height: 10, borderRadius: 5 },
  footer: { padding: spacing.screen, gap: spacing.m, borderTopWidth: 1, borderTopColor: theme.border, backgroundColor: theme.surface },
  protocol: { backgroundColor: theme.surface, padding: spacing.l, gap: spacing.xl, borderRadius: theme.radius.control },
  heading: { flexDirection: 'row', alignItems: 'center', gap: spacing.s, marginBottom: spacing.xs },
  headingText: { flex: 1, fontFamily: theme.font.semibold, fontSize: 15, color: theme.text },
  line: { flexDirection: 'row', alignItems: 'center', gap: spacing.s, minHeight: 48, borderBottomWidth: 1, borderColor: theme.border },
  rowLabel: { flexShrink: 1, fontFamily: theme.font.medium, color: theme.textMuted, fontSize: 13, lineHeight: 18 },
  dateValue: { fontFamily: theme.font.semibold, fontSize: 16, fontVariant: ['tabular-nums'], color: theme.text, minHeight: 46, width: 116, marginLeft: 'auto', padding: 0, textAlign: 'right' },
  dateHint: { marginTop: spacing.s },
  focused: { borderColor: theme.brandOn },
  accent: { color: theme.brandOn, fontFamily: theme.font.medium, fontSize: 14 },
  codeRow: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.m, paddingVertical: spacing.m, minHeight: 48, borderBottomWidth: 1, borderColor: theme.border },
  code: { color: theme.brandOn, fontFamily: theme.font.semibold, fontSize: 14, lineHeight: 20, paddingRight: spacing.m, borderRightWidth: 1, borderColor: theme.border },
  codeTitle: { flex: 1, fontFamily: theme.font.medium, fontSize: 14, lineHeight: 20, color: theme.text },
  codeActions: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap' },
  link: { minHeight: 44, justifyContent: 'center' },
  search: { fontFamily: theme.font.regular, color: theme.text, fontSize: 16, minHeight: 48, paddingHorizontal: 0, borderBottomWidth: 1, borderColor: theme.border },
  noteField: { borderBottomWidth: 1, borderColor: theme.border },
  multiline: { minHeight: 65, textAlignVertical: 'top', paddingVertical: spacing.s, paddingHorizontal: 0, fontFamily: theme.font.regular, color: theme.text, fontSize: 16, lineHeight: 22 },
  audience: { flexDirection: 'row', alignItems: 'center', gap: spacing.s },
});
