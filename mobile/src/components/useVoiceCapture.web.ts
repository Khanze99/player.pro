import { type RefObject, useCallback, useEffect, useRef } from 'react';

import type { VoiceBuffer } from './voice';

export function useVoiceCapture(buffer: RefObject<VoiceBuffer | null>, onInterrupted: () => void) {
  const release = useRef<(() => void) | null>(null);
  const stopCapture = useCallback(() => {
    const cleanup = release.current;
    release.current = null;
    cleanup?.();
  }, []);

  useEffect(() => {
    const hide = () => {
      stopCapture();
      onInterrupted();
    };
    const visibilityChanged = () => {
      if (document.hidden) hide();
    };
    document.addEventListener('visibilitychange', visibilityChanged);
    window.addEventListener('pagehide', hide);
    return () => {
      document.removeEventListener('visibilitychange', visibilityChanged);
      window.removeEventListener('pagehide', hide);
      stopCapture();
    };
  }, [onInterrupted, stopCapture]);

  async function startCapture() {
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext || !window.AudioWorkletNode) {
      throw new Error('Unsupported browser');
    }
    stopCapture();
    const context = new AudioContext();
    let mic: MediaStream | undefined;
    let processor: AudioWorkletNode | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const cleanup = () => {
      clearTimeout(timer);
      mic?.getTracks().forEach((track) => track.stop());
      if (processor) {
        processor.port.close();
        processor.disconnect();
      }
      void context.close().catch(() => {});
    };
    release.current = cleanup;
    const interrupt = () => {
      if (release.current !== cleanup) return;
      stopCapture();
      onInterrupted();
    };

    try {
      // Safari needs resume() in the user gesture, before awaiting microphone access.
      const setup = Promise.all([
        context.resume(),
        context.audioWorklet.addModule('/voice-pcm.js'),
        navigator.mediaDevices.getUserMedia({ audio: true }).then((stream) => {
          // The permission dialog can resolve after cancellation or navigation.
          if (release.current !== cleanup) {
            stream.getTracks().forEach((track) => track.stop());
            return;
          }
          mic = stream;
          stream.getAudioTracks()[0].onended = interrupt;
        }),
      ]);
      // A browser may leave a permission request pending indefinitely.
      const timeout = new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error('Microphone timeout')), 30_000);
      });
      await Promise.race([setup, timeout]);
      clearTimeout(timer);
      if (release.current !== cleanup || !mic) return false;
      processor = new AudioWorkletNode(context, 'voice-pcm', {
        channelCount: 1,
        channelCountMode: 'explicit',
      });
      processor.onprocessorerror = interrupt;
      processor.port.onmessage = ({ data }: MessageEvent<ArrayBuffer>) => {
        if (release.current !== cleanup) return;
        buffer.current?.push({
          data,
          sampleRate: context.sampleRate,
          channels: 1,
          timestamp: context.currentTime,
        });
      };
      context.createMediaStreamSource(mic).connect(processor).connect(context.destination);
      return true;
    } catch (error) {
      if (release.current === cleanup) stopCapture();
      if (error instanceof DOMException && error.name === 'NotAllowedError') return false;
      throw error;
    }
  }

  return { startCapture, stopCapture };
}
