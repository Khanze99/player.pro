import {
  getRecordingPermissionsAsync,
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioStream,
} from 'expo-audio';
import { type RefObject, useCallback, useEffect, useRef } from 'react';
import { AppState, Platform } from 'react-native';

import type { VoiceBuffer } from './voice';

function resetMode() {
  void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
}

export function useVoiceCapture(buffer: RefObject<VoiceBuffer | null>, onInterrupted: () => void) {
  const askingPermission = useRef(false);
  const resume = useRef<(() => void) | null>(null);
  const { stream } = useAudioStream({
    sampleRate: 16000,
    channels: 1,
    encoding: 'int16',
    onBuffer: (b) => buffer.current?.push(b),
  });

  const stopCapture = useCallback(() => {
    stream.stop();
    resetMode();
  }, [stream]);

  useEffect(() => {
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') resume.current?.();
      if (state !== 'background') return;
      // Android может приостановить Activity на время системного запроса микрофона.
      if (Platform.OS === 'android' && askingPermission.current) return;
      buffer.current = null;
      if (stream.isStreaming) stopCapture();
      onInterrupted();
    });
    return () => {
      sub.remove();
      resume.current?.();
      // useAudioStream освобождает нативный поток при размонтировании.
      resetMode();
    };
  }, [buffer, onInterrupted, stopCapture, stream]);

  async function startCapture() {
    let permission = await getRecordingPermissionsAsync();
    if (!buffer.current) return false;
    if (!permission.granted && permission.canAskAgain) {
      askingPermission.current = true;
      try {
        permission = await requestRecordingPermissionsAsync();
      } finally {
        askingPermission.current = false;
      }
    }
    if (!permission.granted || !buffer.current) return false;
    // Результат диалога иногда приходит раньше onResume. Не запускаем микрофон в фоне.
    if (Platform.OS === 'android' && AppState.currentState !== 'active') {
      await new Promise<void>((resolve) => {
        const timer = setTimeout(() => resume.current?.(), 2000);
        resume.current = () => {
          clearTimeout(timer);
          resume.current = null;
          resolve();
        };
      });
      if (!buffer.current) return false;
      if (AppState.currentState !== 'active') throw new Error('Microphone requires foreground');
    }
    await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
    if (!buffer.current) {
      resetMode();
      return false;
    }
    await stream.start();
    return true;
  }
  return { startCapture, stopCapture };
}
