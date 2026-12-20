import { requestRecordingPermissionsAsync, setAudioModeAsync, useAudioStream } from 'expo-audio';
import { type RefObject, useCallback, useEffect } from 'react';

import type { VoiceBuffer } from './voice';

function resetMode() {
  void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
}

export function useVoiceCapture(buffer: RefObject<VoiceBuffer | null>, _onInterrupted: () => void) {
  const { stream } = useAudioStream({
    sampleRate: 16000,
    channels: 1,
    encoding: 'int16',
    onBuffer: (b) => buffer.current?.push(b),
  });

  // useAudioStream releases the native recorder on unmount.
  useEffect(() => resetMode, []);

  const stopCapture = useCallback(() => {
    stream.stop();
    resetMode();
  }, [stream]);

  async function startCapture() {
    const permission = await requestRecordingPermissionsAsync();
    if (!permission.granted || !buffer.current) return false;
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
