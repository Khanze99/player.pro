/** @jest-environment jsdom */
import { afterEach, beforeEach, expect, jest, test } from '@jest/globals';
import { act, type ReactNode, useEffect } from 'react';

import { useVoiceCapture } from './useVoiceCapture.web';
import { VoiceBuffer } from './voice';

type Root = { render(node: ReactNode): void; unmount(): void };
const { createRoot } = jest.requireActual<{ createRoot(node: HTMLElement): Root }>('react-dom/client');
const getUserMedia = jest.fn<() => Promise<MediaStream>>();
const interrupted = jest.fn();
const track = { stop: jest.fn(), onended: null as (() => void) | null };
const stream = { getTracks: () => [track], getAudioTracks: () => [track] } as unknown as MediaStream;
const closeContext = jest.fn(async () => {});
const port = { onmessage: null as null | ((event: { data: ArrayBuffer }) => void), close: jest.fn() };
const buffer = { current: new VoiceBuffer() };
let root: Root;
let capture: ReturnType<typeof useVoiceCapture>;

function Harness() {
  const recorder = useVoiceCapture(buffer, interrupted);
  useEffect(() => {
    capture = recorder;
  }, [recorder]);
  return null;
}

beforeEach(() => {
  jest.clearAllMocks();
  Object.assign(globalThis, {
    IS_REACT_ACT_ENVIRONMENT: true,
    AudioContext: class {
      sampleRate = 48000;
      audioWorklet = { addModule: async () => {} };
      resume = async () => {};
      createMediaStreamSource = () => ({ connect: (node: AudioWorkletNode) => node });
      close = closeContext;
    },
    AudioWorkletNode: class {
      port = port;
      connect() {}
      disconnect() {}
    },
  });
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia } });
  getUserMedia.mockResolvedValue(stream);
  buffer.current = new VoiceBuffer();
  root = createRoot(document.createElement('div'));
  act(() => root.render(<Harness />));
});

afterEach(() => {
  act(() => root.unmount());
  jest.useRealTimers();
});

test('downsamples browser PCM and ignores later buffers after stopping', async () => {
  expect(await capture.startCapture()).toBe(true);
  const event = { data: new Int16Array(48000).fill(-1234).buffer };
  port.onmessage!(event);
  capture.stopCapture();
  port.onmessage!(event);
  expect(buffer.current.finish().byteLength).toBe(32000);
  expect(buffer.current.hasSignal).toBe(true);
  expect(track.stop).toHaveBeenCalledTimes(1);
  expect(port.close).toHaveBeenCalled();
  expect(closeContext).toHaveBeenCalled();
});

test('permission denial releases the context and leaves manual input available', async () => {
  getUserMedia.mockRejectedValueOnce(new DOMException('Denied', 'NotAllowedError'));
  expect(await capture.startCapture()).toBe(false);
  expect(closeContext).toHaveBeenCalledTimes(1);
});

test('cancelling while permission is pending stops a late stream', async () => {
  const started = capture.startCapture();
  capture.stopCapture();
  expect(await started).toBe(false);
  expect(track.stop).toHaveBeenCalledTimes(1);
});

test('a stalled permission prompt times out and releases a late microphone', async () => {
  jest.useFakeTimers();
  let grant!: (mic: MediaStream) => void;
  getUserMedia.mockReturnValueOnce(
    new Promise((resolve) => {
      grant = resolve;
    }),
  );
  const pending = expect(capture.startCapture()).rejects.toThrow('Microphone timeout');
  await jest.advanceTimersByTimeAsync(30000);
  await pending;
  grant(stream);
  await Promise.resolve();
  expect(track.stop).toHaveBeenCalledTimes(1);
  expect(closeContext).toHaveBeenCalledTimes(1);
});

test('leaving the page stops the microphone and dismisses the recorder', async () => {
  await capture.startCapture();
  window.dispatchEvent(new Event('pagehide'));
  expect(track.stop).toHaveBeenCalledTimes(1);
  expect(interrupted).toHaveBeenCalledTimes(1);
});

test('switching tabs stops web capture even without a pagehide event', async () => {
  await capture.startCapture();
  const hidden = jest.spyOn(document, 'hidden', 'get').mockReturnValue(true);
  try {
    document.dispatchEvent(new Event('visibilitychange'));
    expect(track.stop).toHaveBeenCalledTimes(1);
    expect(interrupted).toHaveBeenCalledTimes(1);
  } finally {
    hidden.mockRestore();
  }
});
