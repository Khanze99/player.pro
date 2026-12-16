// Ежедневный опрос (дизайн-ТЗ 5.3, v3): 5 шкал 1–10 (бар с −/+), карта боли,
// часы сна, пульс покоя, травма/недомогание с типом, комментарий. Цель — ~60 секунд.

import { useRouter } from 'expo-router';
import { useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from 'react-native';
import { useTranslation } from 'react-i18next';

import { ApiError } from '@/api/client';
import {
  todayISO,
  useCycleLogs,
  useFeatures,
  useMyProfile,
  useSubmitWellness,
} from '@/api/hooks';
import type { InjuryType, PainPoint, RecoveryMethod, SymptomType } from '@/api/types';
import { BodyMap } from '@/components/BodyMap';
import { VoiceInput } from '@/components/VoiceInput';
import { mergePoints } from '@/components/voice';
import { Button } from '@/components/Button';
import { OptionChips } from '@/components/OptionChips';
import { PainLevelScale } from '@/components/PainLevelScale';
import { RecoveryMethods } from '@/components/RecoveryMethods';
import { ScaleBar } from '@/components/ScaleBar';
import { Screen } from '@/components/Screen';
import { useToast } from '@/components/Toast';
import { MicroLabel, ScreenTitle } from '@/components/Typography';
import { spacing, type Theme, useStyles, useTheme } from '@/theme';

const SLEEP_HOURS_MIN = 3;
const SLEEP_HOURS_MAX = 12;
// Тот же порог, что и в backend/app/services/dashboard_service.py (PAIN_THRESHOLD):
// там soreness >= 7 уже считается «есть боль» для отчёта тренеру/врачу. Раз это
// порог, после которого коуч/медик должны увидеть боль, с этого же порога нужно
// заставить игрока указать где, иначе отчёт получит флаг без локации.
const PAIN_THRESHOLD = 7;
const INJURY_TYPES: readonly InjuryType[] = [
  'muscle',
  'joint',
  'ligament',
  'tendon',
  'bone',
  'bruise',
  'other',
];
const SYMPTOM_TYPES: readonly SymptomType[] = [
  'illness',
  'fever',
  'cough',
  'sore_throat',
  'headache',
  'gastro',
  'fatigue',
  'other',
];

export default function Wellness() {
  const th = useTheme();
  const styles = useStyles(makeStyles);
  const { t } = useTranslation();
  const router = useRouter();
  const toast = useToast((s) => s.show);
  const submit = useSubmitWellness();
  const features = useFeatures();
  const profile = useMyProfile();
  // Цикл — всегда доступен игроку-женщине, без отдельного «включить» (решение
  // 2026-10-17): день либо отмечается в опросе, либо нет.
  const cycleEnabled = features.data?.cycle === true && profile.data?.sex === 'female';
  const cycleLogs = useCycleLogs(1, cycleEnabled);

  const [sleep, setSleep] = useState<number | null>(null);
  const [energy, setEnergy] = useState<number | null>(null);
  const [soreness, setSoreness] = useState<number | null>(null);
  const [stress, setStress] = useState<number | null>(null);
  const [mood, setMood] = useState<number | null>(null);
  const [sleepHours, setSleepHours] = useState<number | null>(null);
  const [restingHr, setRestingHr] = useState('');
  const [weight, setWeight] = useState('');
  const [painPoints, setPainPoints] = useState<PainPoint[]>([]);
  const [mapVersion, setMapVersion] = useState(0);
  const [injury, setInjury] = useState(false);
  const [injuryType, setInjuryType] = useState<InjuryType | null>(null);
  const [injuryDetails, setInjuryDetails] = useState('');
  const [symptom, setSymptom] = useState(false);
  const [symptomType, setSymptomType] = useState<SymptomType | null>(null);
  const [symptomDetails, setSymptomDetails] = useState('');
  const [recoveryMethods, setRecoveryMethods] = useState<RecoveryMethod[]>([]);
  const [comment, setComment] = useState('');
  const [periodDay, setPeriodDay] = useState(false);
  const [periodPainLevel, setPeriodPainLevel] = useState<number | null>(null);
  const [periodSeeded, setPeriodSeeded] = useState(false);

  // Предзаполняем из уже стоящей за сегодня отметки (если она есть) — спортсменка
  // может поправить руками.
  if (cycleEnabled && cycleLogs.data && !periodSeeded) {
    setPeriodSeeded(true);
    const todayLog = cycleLogs.data.find((l) => l.date === todayISO());
    setPeriodDay(todayLog?.on_period ?? false);
  }

  const scales = [sleep, energy, soreness, stress, mood];
  const done = scales.filter((v) => v !== null).length + (sleepHours !== null ? 1 : 0);

  // Травма или высокая боль: локация на карте обязательна, иначе тренер/врач
  // получит голый флаг без «где именно» (см. постановку задачи).
  const painMapRequired = injury || (soreness !== null && soreness >= PAIN_THRESHOLD);
  const painMapOk = !painMapRequired || painPoints.length > 0;
  const injuryTypeOk = !injury || injuryType !== null;

  const complete = scales.every((v) => v !== null) && painMapOk && injuryTypeOk;

  const save = async () => {
    try {
      await submit.mutateAsync({
        date: todayISO(),
        mood: mood!,
        energy: energy!,
        sleep_quality: sleep!,
        sleep_hours: sleepHours,
        stress: stress!,
        soreness: soreness!,
        injury,
        injury_type: injury ? injuryType : null,
        injury_details: injury && injuryType === 'other' && injuryDetails.trim() ? injuryDetails.trim() : null,
        symptom,
        symptom_type: symptom ? symptomType : null,
        symptom_details:
          symptom && symptomType === 'other' && symptomDetails.trim() ? symptomDetails.trim() : null,
        resting_hr: restingHr ? Number(restingHr) : null,
        weight_kg: weight ? Number(weight) : null,
        comment: comment.trim() ? comment.trim() : null,
        pain_points: painPoints,
        recovery_methods: recoveryMethods,
        period_day: cycleEnabled ? periodDay : null,
        period_pain_level: cycleEnabled && periodDay ? periodPainLevel : null,
      });
      toast(t('common.saved'));
      router.back();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        toast(t('wellness.alreadyFilled'));
        router.back();
        return;
      }
      // Без сети экран не закрываем: ответы остаются на месте, отправит кнопкой
      toast(e instanceof ApiError ? e.detail : t('common.noConnection'));
    }
  };

  return (
    <Screen edges={['top', 'bottom']}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={styles.header}>
          <ScreenTitle>{t('wellness.title')}</ScreenTitle>
          <View style={styles.progressBadge}>
            <Text style={styles.progress}>{t('wellness.progress', { done, total: 6 })}</Text>
          </View>
        </View>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
          {features.data?.voice && Platform.OS !== 'web' && (
            <VoiceInput
              form="wellness"
              onApply={(draft) => {
                if (draft.sleep_quality != null) setSleep(draft.sleep_quality);
                if (draft.sleep_hours != null) setSleepHours(draft.sleep_hours);
                if (draft.energy != null) setEnergy(draft.energy);
                if (draft.mood != null) setMood(draft.mood);
                if (draft.soreness != null) setSoreness(draft.soreness);
                if (draft.stress != null) setStress(draft.stress);
                if (draft.resting_hr != null) setRestingHr(String(draft.resting_hr));
                if (draft.comment) setComment(draft.comment);
                if (draft.recovery_methods?.length) {
                  setRecoveryMethods([...new Set([...recoveryMethods, ...draft.recovery_methods])]);
                }
                if (draft.pain_points?.length) {
                  setPainPoints(mergePoints(painPoints, draft.pain_points));
                  setMapVersion((v) => v + 1);
                }
              }}
            />
          )}
          <ScaleBar
            label={t('wellness.sleep')}
            lowLabel={t('wellness.sleepLow')}
            highLabel={t('wellness.sleepHigh')}
            value={sleep}
            onChange={setSleep}
          />
          <ScaleBar
            label={t('wellness.energy')}
            lowLabel={t('wellness.energyLow')}
            highLabel={t('wellness.energyHigh')}
            value={energy}
            onChange={setEnergy}
          />
          <ScaleBar
            label={t('wellness.soreness')}
            lowLabel={t('wellness.sorenessLow')}
            highLabel={t('wellness.sorenessHigh')}
            value={soreness}
            onChange={setSoreness}
          />
          <ScaleBar
            label={t('wellness.stress')}
            lowLabel={t('wellness.stressLow')}
            highLabel={t('wellness.stressHigh')}
            value={stress}
            onChange={setStress}
          />
          <ScaleBar
            label={t('wellness.mood')}
            lowLabel={t('wellness.moodLow')}
            highLabel={t('wellness.moodHigh')}
            value={mood}
            onChange={setMood}
          />

          <MicroLabel style={styles.section}>{t('wellness.painMapTitle')}</MicroLabel>
          <BodyMap
            key={mapVersion}
            value={painPoints}
            onChange={setPainPoints}
            severity={soreness ?? 5}
          />
          {painMapRequired && painPoints.length === 0 && (
            <Text style={styles.requiredHint}>{t('wellness.painMapRequired')}</Text>
          )}

          <ScaleBar
            label={t('wellness.sleepHours')}
            lowLabel={`${SLEEP_HOURS_MIN} ${t('wellness.sleepHoursUnit')}`}
            highLabel={`${SLEEP_HOURS_MAX} ${t('wellness.sleepHoursUnit')}`}
            value={sleepHours}
            onChange={setSleepHours}
            min={SLEEP_HOURS_MIN}
            max={SLEEP_HOURS_MAX}
            formatValue={(v) => `${v} ${t('wellness.sleepHoursUnit')}`}
          />

          <Text style={styles.sectionLabel}>{t('wellness.restingHr')}</Text>
          <TextInput
            style={styles.hrInput}
            value={restingHr}
            onChangeText={(v) => setRestingHr(v.replace(/\D/g, '').slice(0, 3))}
            keyboardType="number-pad"
            placeholder="—"
            placeholderTextColor={th.textMuted}
            accessibilityLabel={t('wellness.restingHr')}
          />

          <Text style={styles.sectionLabel}>{t('wellness.weightLabel')}</Text>
          <TextInput
            style={styles.hrInput}
            value={weight}
            // decimal, одна точка, максимум 1 знак после — те же границы 30–250,
            // что у ck_wellness_weight_kg/ck_athlete_weight_kg (бэкенд всё равно проверит)
            onChangeText={(v) => setWeight(v.replace(/[^\d.]/g, '').replace(/^(\d*\.\d).*$/, '$1'))}
            keyboardType="decimal-pad"
            placeholder={profile.data?.weight_kg != null ? String(profile.data.weight_kg) : '—'}
            placeholderTextColor={th.textMuted}
            accessibilityLabel={t('wellness.weightLabel')}
          />

          <View style={styles.toggleRow}>
            <Text style={styles.toggleLabel}>{t('wellness.injury')}</Text>
            <Switch
              value={injury}
              onValueChange={setInjury}
              trackColor={{ true: th.risk, false: th.surface2 }}
            />
          </View>
          {injury && (
            <>
              <Text style={styles.subLabel}>{t('wellness.injuryTypeLabel')}</Text>
              <OptionChips
                options={INJURY_TYPES}
                value={injuryType}
                onSelect={setInjuryType}
                labelFor={(v) => t(`wellness.injuryType.${v}`)}
              />
              {!injuryType && <Text style={styles.requiredHint}>{t('wellness.injuryTypeRequired')}</Text>}
              {injuryType === 'other' && (
                <TextInput
                  style={styles.detailsInput}
                  value={injuryDetails}
                  onChangeText={setInjuryDetails}
                  placeholder={t('wellness.details')}
                  placeholderTextColor={th.textMuted}
                  maxLength={512}
                />
              )}
            </>
          )}

          <View style={styles.toggleRow}>
            <Text style={styles.toggleLabel}>{t('wellness.symptom')}</Text>
            <Switch
              value={symptom}
              onValueChange={setSymptom}
              trackColor={{ true: th.caution, false: th.surface2 }}
            />
          </View>
          {symptom && (
            <>
              <Text style={styles.subLabel}>{t('wellness.symptomTypeLabel')}</Text>
              <OptionChips
                options={SYMPTOM_TYPES}
                value={symptomType}
                onSelect={setSymptomType}
                labelFor={(v) => t(`wellness.symptomType.${v}`)}
              />
              {symptomType === 'other' && (
                <TextInput
                  style={styles.detailsInput}
                  value={symptomDetails}
                  onChangeText={setSymptomDetails}
                  placeholder={t('wellness.details')}
                  placeholderTextColor={th.textMuted}
                  maxLength={512}
                />
              )}
            </>
          )}

          {cycleEnabled && (
            <>
              <View style={styles.toggleRow}>
                <Text style={styles.toggleLabel}>{t('wellness.periodDay')}</Text>
                <Switch
                  value={periodDay}
                  onValueChange={setPeriodDay}
                  trackColor={{ true: th.risk, false: th.surface2 }}
                />
              </View>
              {periodDay && (
                <PainLevelScale
                  label={t('cycle.painLevel')}
                  value={periodPainLevel}
                  onChange={setPeriodPainLevel}
                />
              )}
            </>
          )}

          <Text style={styles.sectionLabel}>{t('wellness.recoveryTitle')}</Text>
          <RecoveryMethods value={recoveryMethods} onChange={setRecoveryMethods} />

          <Text style={styles.sectionLabel}>{t('wellness.comment')}</Text>
          <TextInput
            style={styles.commentInput}
            value={comment}
            onChangeText={setComment}
            placeholder={t('wellness.commentPlaceholder')}
            placeholderTextColor={th.textMuted}
            multiline
            maxLength={1000}
          />
        </ScrollView>
        <View style={styles.footer}>
          <Button
            title={t('common.save')}
            onPress={() => void save()}
            disabled={!complete}
            loading={submit.isPending}
          />
        </View>
      </KeyboardAvoidingView>
    </Screen>
  );
}

const makeStyles = (th: Theme) => StyleSheet.create({
  flex: { flex: 1 },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    padding: spacing.screen,
    paddingBottom: spacing.m,
  },
  progressBadge: {
    backgroundColor: th.surface2,
    borderWidth: 1,
    borderColor: th.border,
    borderRadius: th.radius.chip,
    paddingHorizontal: spacing.m,
    paddingVertical: 6,
  },
  progress: {
    fontFamily: th.font.semibold,
    fontSize: 11,
    color: th.textMuted,
    letterSpacing: 1,
    fontVariant: ['tabular-nums'],
  },
  content: { paddingHorizontal: spacing.screen, paddingBottom: spacing.xxl },
  section: { marginBottom: spacing.m },
  sectionLabel: {
    fontFamily: th.font.semibold,
    fontSize: 18,
    color: th.text,
    marginTop: spacing.xl,
    marginBottom: spacing.m,
  },
  requiredHint: {
    fontFamily: th.font.medium,
    fontSize: 12.5,
    color: th.risk,
    marginTop: spacing.s,
  },
  subLabel: {
    fontFamily: th.font.medium,
    fontSize: 13,
    color: th.textMuted,
    marginTop: spacing.s,
    marginBottom: spacing.s,
  },
  hrInput: {
    backgroundColor: th.surface2,
    borderWidth: 1,
    borderColor: th.border,
    borderRadius: th.radius.control,
    minHeight: 56,
    paddingHorizontal: spacing.l,
    color: th.text,
    fontFamily: th.font.semibold,
    fontSize: 20,
    width: 120,
  },
  toggleRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    minHeight: 48,
    marginTop: spacing.l,
  },
  toggleLabel: { fontFamily: th.font.semibold, fontSize: 18, color: th.text },
  detailsInput: {
    backgroundColor: th.surface2,
    borderWidth: 1,
    borderColor: th.border,
    borderRadius: th.radius.control,
    minHeight: 48,
    marginTop: spacing.s,
    paddingHorizontal: spacing.l,
    color: th.text,
    fontFamily: th.font.regular,
    fontSize: 15,
  },
  commentInput: {
    backgroundColor: th.surface2,
    borderWidth: 1,
    borderColor: th.border,
    borderRadius: th.radius.control,
    minHeight: 80,
    paddingHorizontal: spacing.l,
    paddingTop: spacing.m,
    color: th.text,
    fontFamily: th.font.regular,
    fontSize: 15,
    textAlignVertical: 'top',
  },
  footer: { padding: spacing.screen, paddingTop: spacing.m },
});
