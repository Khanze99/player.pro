/** @jest-environment jsdom */
import { afterEach, beforeEach, expect, jest, test } from '@jest/globals';
import { act, type ReactNode } from 'react';

import { VoiceInput } from './VoiceInput';

type Root = { render(node: ReactNode): void; unmount(): void };
const { createRoot } = jest.requireActual<{ createRoot(node: HTMLElement): Root }>('react-dom/client');
const mockStream = { start: jest.fn(async () => {}), stop: jest.fn(), isStreaming: false };
const mockPermission = jest.fn(async () => ({ granted: true, canAskAgain: true }));
const mockRequest = jest.fn(async () => ({ granted: true, canAskAgain: true }));
const mockState = {
  currentState: 'active',
  addEventListener: (_event: string, handler: (value: string) => void) => {
    change = (value) => {
      mockState.currentState = value;
      handler(value);
    };
    return { remove: jest.fn() };
  },
};
let change: (value: string) => void;
let root: Root;
let container: HTMLElement;

// Babel в jest-expo/node преобразует импорты React Native в отдельные web-модули.
jest.mock('react-native-web/dist/exports/AppState', () => ({
  __esModule: true,
  get default() { return mockState; },
}));
jest.mock('react-native-web/dist/exports/Platform', () => ({ OS: 'android' }));
jest.mock('react-native-web/dist/exports/Modal', () => {
  return function MockModal({ children }: { children: ReactNode }) {
    return <section>{children}</section>;
  };
});
jest.mock('expo-linear-gradient', () => ({ LinearGradient: 'div' }));
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: 'ru' } }),
}));
jest.mock('@/theme', () => ({ useTheme: () => ({ gradients: {}, font: {}, radius: {} }) }));
jest.mock('@/api/client', () => ({ API_URL: 'https://example.test' }));
jest.mock('./Button', () => ({ Button: 'button' }));
jest.mock('./OutlineButton', () => ({
  OutlineButton: ({ onPress, title }: { onPress: () => void; title: string }) =>
    <button onClick={onPress}>{title}</button>,
}));
// jest-expo/node по умолчанию выбирает web-реализацию.
jest.mock('./useVoiceCapture', () => jest.requireActual('./useVoiceCapture.ts'));
jest.mock('expo-audio', () => ({
  getRecordingPermissionsAsync: () => mockPermission(),
  requestRecordingPermissionsAsync: () => mockRequest(),
  setAudioModeAsync: async () => {},
  useAudioStream: () => ({ stream: mockStream }),
}));

async function tap(label: string) {
  const button = Array.from(container.querySelectorAll('button')).find((b) => b.textContent === label);
  if (!button) throw new Error('Missing button ' + label);
  await act(async () => button.click());
}

beforeEach(async () => {
  jest.clearAllMocks();
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
  mockState.currentState = 'active';
  mockStream.isStreaming = false;
  container = document.createElement('div');
  root = createRoot(container);
  act(() => root.render(<VoiceInput form="wellness" onApply={jest.fn()} />));
  await tap('voice.title');
});

afterEach(() => {
  act(() => root.unmount());
  jest.useRealTimers();
});

test('готовый доступ не запрашиваем повторно, сворачивание останавливает запись', async () => {
  await tap('voice.start');
  expect(mockRequest).not.toHaveBeenCalled();
  expect(container.textContent).toContain('voice.stop');
  mockStream.isStreaming = true;
  act(() => change('background'));
  expect(mockStream.stop).toHaveBeenCalledTimes(1);
  expect(container.querySelector('section')).toBeNull();
});

function grantWhileBackgrounded() {
  mockPermission.mockResolvedValueOnce({ granted: false, canAskAgain: true });
  mockRequest.mockImplementationOnce(async () => {
    change('background');
    return { granted: true, canAskAgain: true };
  });
}

test('Android возвращает разрешение до active, окно остаётся и запись начинается после возврата', async () => {
  grantWhileBackgrounded();
  await tap('voice.start');
  expect(container.textContent).toContain('voice.starting');
  expect(mockStream.start).not.toHaveBeenCalled();
  await act(async () => change('active'));
  expect(mockStream.start).toHaveBeenCalledTimes(1);
  expect(container.textContent).toContain('voice.stop');
});

test('отказ в системном диалоге показывает причину в окне записи', async () => {
  mockPermission.mockResolvedValueOnce({ granted: false, canAskAgain: true });
  mockRequest.mockImplementationOnce(async () => {
    change('background');
    change('active');
    return { granted: false, canAskAgain: false };
  });
  await tap('voice.start');
  expect(container.textContent).toContain('voice.permission');
  expect(mockStream.start).not.toHaveBeenCalled();
});

test('отмена при ожидании возврата из диалога исключает поздний запуск', async () => {
  grantWhileBackgrounded();
  await tap('voice.start');
  await tap('common.cancel');
  await act(async () => change('active'));
  expect(mockStream.start).not.toHaveBeenCalled();
});

test('если приложение осталось в фоне, запись не включается при позднем возврате', async () => {
  jest.useFakeTimers();
  grantWhileBackgrounded();
  await tap('voice.start');
  await act(async () => { await jest.advanceTimersByTimeAsync(3000); });
  await act(async () => change('active'));
  expect(container.textContent).toContain('voice.error');
  expect(mockStream.start).not.toHaveBeenCalled();
});
