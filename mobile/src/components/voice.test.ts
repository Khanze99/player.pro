import { expect, test } from '@jest/globals';
import { mergePoints, VoiceBuffer, voiceLanguage, voiceRequest } from './voice';

test('mono PCM has a hard 29 second limit and preserves signed samples', () => {
  const pcm = new VoiceBuffer();
  const data = new Int16Array(48000).fill(-1000).buffer;
  for (let i = 0; i < 31; i++) pcm.push({ data, sampleRate: 48000, channels: 1, timestamp: i });
  const samples = new Int16Array(pcm.finish());
  expect(samples.length).toBe(29 * 16000);
  expect(samples[0]).toBe(-1000);
});

test('44.1 kHz conversion carries fractional timing across callbacks', () => {
  const pcm = new VoiceBuffer();
  for (let i = 0; i < 100; i++)
    pcm.push({ data: new ArrayBuffer(882), sampleRate: 44100, channels: 1, timestamp: i / 100 });
  expect(pcm.finish().byteLength).toBe(32000);
});

test('silence is rejected and meter resets without losing recorded signal', () => {
  const pcm = new VoiceBuffer();
  const push = (value: number) => pcm.push({
    data: new Int16Array(16000).fill(value).buffer, channels: 1, sampleRate: 16000, timestamp: 0,
  });
  push(0);
  expect(pcm.hasSignal).toBe(false);
  push(-2000);
  expect(pcm.readLevel()).toBeGreaterThan(0);
  expect(pcm.readLevel()).toBe(0);
  expect(pcm.hasSignal).toBe(true);
});

test('merge sides independently and preserve manual notes', () => {
  const left = { region: 'calf', side: 'left', severity: 4 } as const;
  const right = { ...left, side: 'right' } as const;
  expect(mergePoints([{ ...left, note: 'после бега' }, right], [{ ...left, severity: 6 }])).toEqual(
    [{ ...left, severity: 6, note: 'после бега' }, right],
  );
});

test.each(['ru', 'en', 'es'])('voice request follows the %s locale', (locale) => {
  const body = new ArrayBuffer(16000);
  const request = voiceRequest(body, voiceLanguage(locale));
  expect(request.body).toBe(body);
  expect(request.headers).toMatchObject({ 'X-Voice-Language': locale, 'X-Voice-Consent': 'yes' });
});

test.each([
  ['es-MX', 'es'],
  ['en-US', 'en'],
  ['ru-RU', 'ru'],
])('voice follows the active language for %s', (locale, expected) => {
  const request = voiceRequest(new ArrayBuffer(16000), voiceLanguage(locale));
  expect(request.headers).toMatchObject({ 'X-Voice-Language': expected });
});
