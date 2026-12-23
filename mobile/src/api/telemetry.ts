import { useEffect } from 'react';
import { Platform } from 'react-native';

import { session } from '../auth/session';
import { API_URL } from './client';

type EventKind = 'js_error' | 'unhandled_rejection' | 'render_error';

const lastError = new Map<EventKind, number>();

// A failed signal must never refresh credentials, sign the user out or retry itself.
export async function signal(event: EventKind): Promise<boolean> {
  const { accessToken, status } = session.getState();
  if (!accessToken || status !== 'active') return false;
  const now = Date.now();
  if (now - (lastError.get(event) ?? 0) < 10_000) return false;
  lastError.set(event, now);
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 4000);
  try {
    const response = await fetch(`${API_URL}/api/v1/telemetry/events`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ platform: Platform.OS === 'web' ? 'pwa' : Platform.OS, event }),
      signal: controller.signal,
    });
    return response.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timeout);
  }
}

export function useClientErrors() {
  useEffect(() => {
    if (Platform.OS !== 'web') {
      const utils = (globalThis as typeof globalThis & {
        ErrorUtils?: {
          getGlobalHandler: () => (error: unknown, fatal?: boolean) => void;
          setGlobalHandler: (fn: (error: unknown, fatal?: boolean) => void) => void;
        };
      }).ErrorUtils;
      if (!utils) return;
      const previous = utils.getGlobalHandler();
      const handler = (error: unknown, fatal?: boolean) => {
        void signal('js_error');
        previous(error, fatal);
      };
      utils.setGlobalHandler(handler);
      return () => { if (utils.getGlobalHandler() === handler) utils.setGlobalHandler(previous); };
    }
    if (typeof window === 'undefined') return;
    const onError = () => { void signal('js_error'); };
    const onRejection = () => { void signal('unhandled_rejection'); };
    window.addEventListener('error', onError);
    window.addEventListener('unhandledrejection', onRejection);
    return () => {
      window.removeEventListener('error', onError);
      window.removeEventListener('unhandledrejection', onRejection);
    };
  }, []);
}
