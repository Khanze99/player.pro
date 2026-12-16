import { requestRecordingPermissionsAsync, setAudioModeAsync, useAudioStream } from 'expo-audio';
import { LinearGradient } from 'expo-linear-gradient';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AppState, Modal, Platform, Pressable, ScrollView, Text, View } from 'react-native';

import { api, ApiError, API_URL } from '@/api/client';
import type { AppLocale } from '@/i18n';
import { useTheme } from '@/theme';
import { Button } from './Button';
import { OutlineButton } from './OutlineButton';
import { type Draft, VoiceBuffer, voiceLanguage, voiceRequest } from './voice';

type Props = { form: 'wellness' | 'rpe'; onApply: (draft: Draft) => void };
type Result = { transcript: string; draft: Draft; performance_suggestion?: number };
type Stage = 'notice' | 'starting' | 'recording' | 'ready' | 'sending' | 'preview' | 'error';

const languages = { ru: 'Русский', en: 'English', es: 'Español' } as const;

function VoiceAction({
  title,
  onPress,
  level,
}: {
  title: string;
  onPress: () => void;
  level?: number;
}) {
  const th = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={title}
      onPress={onPress}
      style={({ pressed }) => ({
        flexDirection: 'row',
        alignItems: 'center',
        alignSelf: 'center',
        gap: 12,
        maxWidth: '100%',
        transform: [{ scale: pressed ? 0.96 : 1 }],
      })}
    >
      <View
        style={{
          padding: 4,
          borderRadius: 30,
          borderWidth: 1,
          borderColor: th.brand,
          shadowColor: th.brand,
          shadowRadius: 10,
          shadowOpacity: 0.32,
          shadowOffset: { width: 0, height: 2 },
        }}
      >
        <LinearGradient
          colors={th.gradients.brand}
          start={{ x: 0, y: 0 }}
          end={{ x: 1, y: 1 }}
          style={{
            width: 48,
            height: 48,
            borderRadius: 24,
            flexDirection: 'row',
            gap: 2,
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          {[8, 17, 26, 13, 21, 9].map((height) => (
            <View
              key={height}
              style={{
                width: 3,
                borderRadius: 2,
                backgroundColor: th.onBrand,
                height: level == null ? height : 4 + height * level,
              }}
            />
          ))}
        </LinearGradient>
      </View>
      <Text style={{ flexShrink: 1, color: th.text, fontSize: 16, fontFamily: th.font.semibold }}>
        {title}
      </Text>
    </Pressable>
  );
}

export function VoiceInput(props: Props) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  if (Platform.OS === 'web' || (!__DEV__ && !API_URL.startsWith('https://'))) return null;
  return (
    <View style={{ marginBottom: 16 }}>
      <VoiceAction title={t('voice.title')} onPress={() => setOpen(true)} />
      {open && <Recorder {...props} close={close} />}
    </View>
  );
}

function Recorder({ form, onApply, close }: Props & { close: () => void }) {
  const th = useTheme();
  const { t, i18n } = useTranslation();
  const [language, setLanguage] = useState(() => voiceLanguage(i18n.resolvedLanguage));
  const [stage, setStage] = useState<Stage>('notice');
  const [seconds, setSeconds] = useState(0);
  const [level, setLevel] = useState(0);
  const [error, setError] = useState('');
  const [result, setResult] = useState<Result>();
  const buffer = useRef<VoiceBuffer | null>(null);
  const active = useRef(true);
  const { stream } = useAudioStream({
    sampleRate: 16000,
    channels: 1,
    encoding: 'int16',
    onBuffer: (b) => buffer.current?.push(b),
  });
  const fail = (message: string) => {
    setError(message);
    setStage('error');
  };
  const stop = useCallback(() => {
    stream.stop();
    void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
    if (!buffer.current?.hasSignal) {
      setError(t('voice.silent'));
      setStage('error');
      return;
    }
    setStage('ready');
  }, [stream, t]);
  useEffect(() => {
    active.current = true;
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'background') close();
    });
    return () => {
      active.current = false;
      sub.remove();
      buffer.current = null;
      // useAudioStream releases the native recorder on unmount.
      void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
    };
  }, [close]);
  useEffect(() => {
    if (stage !== 'recording') return;
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000);
    const meter = setInterval(() => setLevel(buffer.current?.readLevel() ?? 0), 120);
    const limit = setTimeout(stop, 29000);
    return () => {
      clearInterval(timer);
      clearInterval(meter);
      clearTimeout(limit);
    };
  }, [stage, stop]);
  const start = async () => {
    setStage('starting');
    try {
      const permission = await requestRecordingPermissionsAsync();
      if (!active.current) return;
      if (!permission.granted) return fail(t('voice.permission'));
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      if (!active.current) return;
      buffer.current = new VoiceBuffer();
      await stream.start();
      if (active.current) setStage('recording');
    } catch {
      fail(t('voice.error'));
    }
  };
  const send = async () => {
    const body = buffer.current?.finish();
    buffer.current = null;
    if (!body || body.byteLength < 16000) return fail(t('voice.empty'));
    setStage('sending');
    try {
      const data = await api<Result>(`/voice/parse/${form}`, voiceRequest(body, language));
      if (!active.current) return;
      setResult(data);
      setStage('preview');
    } catch (e) {
      fail(
        t(
          e instanceof ApiError && e.status === 429
            ? 'voice.limit'
            : e instanceof ApiError && e.status === 422
              ? 'voice.unheard'
              : 'voice.error',
        ),
      );
    }
  };
  const d = result?.draft;
  const suggested =
    form === 'rpe' && d?.performance == null ? result?.performance_suggestion : undefined;
  const labels = {
    sleep_quality: 'wellness.sleep',
    sleep_hours: 'wellness.sleepHours',
    energy: 'wellness.energy',
    mood: 'wellness.mood',
    stress: 'wellness.stress',
    soreness: 'wellness.soreness',
    resting_hr: 'wellness.restingHr',
    comment: 'wellness.comment',
    exertion: 'rpe.exertion',
    performance: 'rpe.performance',
    duration_min: 'rpe.duration',
  } as const;
  const lines: string[] = [];
  if (d) {
    for (const key of Object.keys(labels) as (keyof typeof labels)[]) {
      if (d[key] != null) lines.push(`${t(labels[key])}: ${d[key]}`);
    }
    for (const point of d.pain_points ?? [])
      lines.push(
        `${t(`wellness.bodyMap.region.${point.region}`)} · ${t(`wellness.bodyMap.side.${point.side}`)}: ${point.severity}/10 ${point.note ?? ''}`,
      );
    for (const method of d.recovery_methods ?? [])
      lines.push(t(`wellness.recoveryMethod.${method}`));
  }
  return (
    <Modal transparent animationType="fade" onRequestClose={close}>
      <View style={{ flex: 1, justifyContent: 'center', padding: 20, backgroundColor: '#0009' }}>
        <View
          style={{
            maxHeight: '85%',
            padding: 20,
            gap: 14,
            backgroundColor: th.surface2,
            borderRadius: th.radius.control,
          }}
        >
          <Text style={{ color: th.text, fontSize: 19, fontFamily: th.font.semibold }}>
            {t('voice.title')}
          </Text>
          <ScrollView style={{ flexGrow: 0 }}>
            <Text style={{ color: th.text, lineHeight: 22 }}>
              {stage === 'error'
                ? error
                : stage === 'preview'
                  ? result?.transcript
                  : t(`voice.${stage}`)}
            </Text>
            {stage === 'notice' && (
              <View style={{ flexDirection: 'row', gap: 6, marginTop: 16, flexWrap: 'wrap' }}>
                {(Object.keys(languages) as AppLocale[]).map((code) => (
                  <Pressable
                    key={code}
                    accessibilityRole="radio"
                    accessibilityState={{ checked: language === code }}
                    onPress={() => setLanguage(code)}
                    style={{
                      flexGrow: 1,
                      paddingHorizontal: 10,
                      minHeight: 44,
                      borderRadius: 22,
                      justifyContent: 'center',
                      alignItems: 'center',
                      backgroundColor: language === code ? th.brand : th.surface,
                    }}
                  >
                    <Text
                      style={{
                        color: language === code ? th.onBrand : th.text,
                        fontFamily: th.font.medium,
                      }}
                    >
                      {languages[code]}
                    </Text>
                  </Pressable>
                ))}
              </View>
            )}
            {stage === 'recording' && (
              <View style={{ gap: 8 }}>
                <Text style={{ color: th.risk, fontSize: 24 }}>● {seconds} / 29</Text>
              </View>
            )}
            {['notice', 'recording'].includes(stage) && (
              <Text style={{ color: th.text, marginTop: 12 }}>
                {t(`voice.${form}`, { lng: language })}
              </Text>
            )}
            {d && (
              <Text style={{ color: th.text, marginTop: 12, lineHeight: 24 }}>
                {lines.join('\n') || (suggested ? '' : t('voice.empty'))}
              </Text>
            )}
            {suggested != null && (
              <Text style={{ color: th.caution, marginTop: 10 }}>
                {t('voice.suggestedPerformance', { score: suggested })}
              </Text>
            )}
            {d?.needs_review && (
              <Text style={{ color: th.caution, marginTop: 10 }}>{t('voice.review')}</Text>
            )}
            {(!!lines.length || suggested != null) && (
              <Text style={{ color: th.text, marginTop: 10 }}>{t('voice.check')}</Text>
            )}
          </ScrollView>
          {stage === 'notice' && <VoiceAction title={t('voice.start')} onPress={start} />}
          {stage === 'recording' && (
            <VoiceAction level={level} title={t('voice.stop')} onPress={stop} />
          )}
          {stage === 'ready' && <Button title={t('voice.send')} onPress={send} />}
          {d && (!!lines.length || suggested != null) && (
            <Button
              title={t('voice.apply')}
              onPress={() => {
                onApply(suggested != null ? { ...d, performance: suggested } : d);
                close();
              }}
            />
          )}
          <View>
            <OutlineButton
              title={t(stage === 'sending' ? 'voice.close' : 'common.cancel')}
              onPress={close}
            />
          </View>
        </View>
      </View>
    </Modal>
  );
}
