import type { AudioStreamBuffer } from 'expo-audio';
import type { PainPoint, RecoveryMethod } from '@/api/types';
import type { AppLocale } from '@/i18n';

export function voiceLanguage(locale?: string): AppLocale {
  const code = locale?.split('-')[0];
  return code === 'ru' || code === 'es' ? code : 'en';
}

export function voiceRequest(body: ArrayBuffer, language: AppLocale): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'audio/pcm', 'X-Voice-Consent': 'yes', 'X-Voice-Language': language },
    body,
  };
}

export type Draft = {
  sleep_quality?: number;
  sleep_hours?: number;
  mood?: number;
  energy?: number;
  stress?: number;
  soreness?: number;
  resting_hr?: number;
  comment?: string;
  pain_points?: PainPoint[];
  recovery_methods?: RecoveryMethod[];
  exertion?: number;
  performance?: number;
  duration_min?: number;
  needs_review: boolean;
};

export function mergePoints(current: PainPoint[], incoming: PainPoint[]) {
  const points = new Map(current.map((p) => [`${p.region}:${p.side}`, p]));
  for (const p of incoming) {
    const key = `${p.region}:${p.side}`;
    points.set(key, { ...points.get(key), ...p });
  }
  return Array.from(points.values());
}

// Hardware may deliver 44.1/48 kHz even when asked for 16 kHz. Average mono
// samples across each output interval, carrying fractional phase across buffers.
export class VoiceBuffer {
  private samples = new Int16Array(29 * 16000);
  private used = 0;
  private peak = 0;
  private recentPeak = 0;
  get hasSignal() {
    return this.peak >= 16;
  }
  readLevel() {
    const level = Math.min(1, Math.sqrt(this.recentPeak / 8192));
    this.recentPeak = 0;
    return level;
  }
  private phase = 0;
  private sum = 0;
  private count = 0;
  push({ data, sampleRate, channels }: AudioStreamBuffer) {
    if (sampleRate < 16000 || channels < 1) return;
    const input = new Int16Array(data);
    for (let i = 0; i < input.length && this.used < this.samples.length; i += channels) {
      this.sum += input[i];
      this.count++;
      this.phase += 16000;
      if (this.phase >= sampleRate) {
        const sample = Math.round(this.sum / this.count);
        this.samples[this.used++] = sample;
        this.recentPeak = Math.max(this.recentPeak, Math.abs(sample));
        this.peak = Math.max(this.peak, this.recentPeak);
        this.phase -= sampleRate;
        this.sum = this.count = 0;
      }
    }
  }
  finish() {
    return this.samples.slice(0, this.used).buffer;
  }
}
