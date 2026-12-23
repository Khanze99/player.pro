import { afterEach, expect, it, jest } from '@jest/globals';
import { session } from '../auth/session';
import { signal } from './telemetry';

jest.mock('react-native', () => ({ Platform: { OS: 'web' } }));
jest.mock('../auth/session', () => ({ session: { getState: jest.fn() } }));
jest.mock('./client', () => ({ API_URL: 'https://test.invalid' }));

afterEach(() => {
  jest.restoreAllMocks();
});

it('does not send errors with a locked or missing session', async () => {
  const request = jest.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('offline'));
  jest.mocked(session.getState).mockReturnValue({ status: 'signedOut', accessToken: null } as ReturnType<typeof session.getState>);
  expect(await signal('js_error')).toBe(false);
  expect(request).not.toHaveBeenCalled();
});

it('only sends the event kind and platform and suppresses repeated errors even offline', async () => {
  const request = jest.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('offline'));
  jest.mocked(session.getState).mockReturnValue({ status: 'active', accessToken: 'test' } as ReturnType<typeof session.getState>);
  expect(await signal('js_error')).toBe(false);
  expect(await signal('js_error')).toBe(false);
  expect(request).toHaveBeenCalledTimes(1);
  expect(request.mock.calls[0][0]).toBe('https://test.invalid/api/v1/telemetry/events');
  expect(JSON.parse(String(request.mock.calls[0][1]?.body))).toEqual({ event: 'js_error', platform: 'pwa' });
});
