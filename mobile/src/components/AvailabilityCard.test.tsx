/** @jest-environment jsdom */
import { afterEach, beforeEach, expect, jest, test } from '@jest/globals';
import { act, type ReactNode } from 'react';

import { AvailabilityCard } from './AvailabilityCard';

const mockSave = jest.fn<(payload: import('@/api/availability-types').AvailabilityPayload) => Promise<unknown>>();
const initialState = {
  athlete_id: 'player', today: '2026-12-22', start_date: '2026-12-01', version: 3,
  status: 'modified', medical: { status: 'modified', effective_from: '2026-12-22' },
  editable_directions: ['medical'], can_view_details: true, can_write_diagnosis: true,
};

const mockState = {
  ...initialState,
  medical: { ...initialState.medical, change: { actor_name: 'Ирина В.', comment: 'Без прыжков' } },
  coaching: { status: 'unavailable', effective_from: '2026-12-21', change: { actor_name: 'Павел К.', comment: 'Пропустить матч' } },
};
let mockFresh = true;

// Expo в тестах импортирует Modal напрямую. Рендерим содержимое без портала.
jest.mock('react-native-web/dist/exports/Modal', () => ({ children }: { children: ReactNode }) => children);
jest.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
jest.mock('expo-crypto', () => ({ randomUUID: () => 'request-id' }));
jest.mock('@/api/client', () => ({ ApiError: Error }));
jest.mock('@/api/availability', () => ({
  useAvailabilityState: () => ({ data: mockState, isFetchedAfterMount: mockFresh }),
  useAvailabilityNotes: () => ({}),
  useChangeAvailability: () => ({ mutateAsync: mockSave }),
  useInjuryCodes: () => ({ data: [{ code: 'S83.5', title: 'Крестообразная связка' }] }),
}));
jest.mock('@/components/Icons', () => ({
  CalendarIcon: () => null, EditIcon: () => null, UserIcon: () => null, PlusIcon: () => null,
}));
jest.mock('@/components/Screen', () => ({ Screen: 'div' }));
jest.mock('@/components/Button', () => ({
  Button: ({ title, onPress }: { title: string; onPress: () => void }) => <button onClick={onPress}>{title}</button>,
}));
jest.mock('@/theme', () => {
  const tokens = jest.requireActual<typeof import('@/theme/tokens')>('@/theme/tokens');
  return {
    ...tokens, useTheme: () => tokens.defaultTheme,
    useStyles: (factory: (theme: typeof tokens.defaultTheme) => unknown) => factory(tokens.defaultTheme),
  };
});

type Root = { render(node: ReactNode): void; unmount(): void };
const { createRoot } = jest.requireActual<{ createRoot(node: HTMLElement): Root }>('react-dom/client');
let root: Root;

const tap = (text: string) => act(async () => {
  const buttons = Array.from(document.querySelectorAll<HTMLElement>('[role="button"], button'));
  buttons.find(button => button.textContent?.includes(text))!.click();
});

function type(label: string, value: string) {
  const field = document.querySelector<HTMLInputElement>(`[aria-label="availabilityEditor.${label}"]`)!;
  act(() => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), 'value')!.set!.call(field, value);
    field.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
  root = createRoot(document.body.appendChild(document.createElement('div')));
  mockFresh = true;
  mockState.can_view_details = true;
  mockState.medical.status = 'modified';
  mockState.coaching.status = 'unavailable';
  mockState.can_write_diagnosis = true;
  mockSave.mockClear().mockResolvedValue({ state: mockState });
});

afterEach(() => {
  act(() => root.unmount());
  document.body.replaceChildren();
});

test('код передаётся только после явного выбора врача', async () => {
  act(() => root.render(<AvailabilityCard athleteId="player" />));
  await tap('editStatus');
  type('comment', 'Без нагрузки');
  type('icd10', 'ПКС');
  await tap('save');
  expect(mockSave).not.toHaveBeenCalled();
  expect(document.body.textContent).toContain('availabilityEditor.pickCode');
  await tap('S83.5');
  await tap('S83.5');
  type('icd10', 'S83.2');
  await tap('cancelCodeEdit');
  expect(document.body.textContent).toContain('S83.5');
  type('injury_date', '19122026');
  type('diagnosis', 'ПКС справа');
  await tap('save');
  expect(mockSave).toHaveBeenCalledWith(expect.objectContaining({ icd10_code: 'S83.5', medical_note: 'ПКС справа', injury_date: '2026-12-19' }));
  expect(document.body.textContent).not.toContain('S83.5');
});

test('право на медицинский статус само по себе не открывает ввод диагноза', async () => {
  mockState.can_write_diagnosis = false;
  act(() => root.render(<AvailabilityCard athleteId="player" />));
  await tap('editStatus');
  expect(document.querySelector('[aria-label="availabilityEditor.comment"]')).toBeTruthy();
  expect(document.querySelector('[aria-label="availabilityEditor.icd10"]')).toBeNull();
  expect(document.querySelector('[aria-label="availabilityEditor.diagnosis"]')).toBeNull();
});

test('в отчёте видны оба актуальных комментария, снятые ограничения исчезают независимо', () => {
  const render = () => act(() => root.render(<AvailabilityCard athleteId="player" />));
  render();
  expect(document.body.textContent).toContain('Ирина В.');
  expect(document.body.textContent).toContain('Без прыжков');
  expect(document.body.textContent).toContain('Павел К.');
  expect(document.body.textContent).toContain('Пропустить матч');
  mockState.medical.status = 'full';
  render();
  expect(document.body.textContent).not.toContain('Без прыжков');
  expect(document.body.textContent).toContain('Пропустить матч');
  mockState.coaching.status = 'full';
  render();
  expect(document.body.textContent).not.toContain('Пропустить матч');
});

test('без права на детали или до проверки доступа комментарии и авторы скрыты', () => {
  for (const [fresh, allowed] of [[false, true], [true, false]]) {
    mockFresh = fresh;
    mockState.can_view_details = allowed;
    act(() => root.render(<AvailabilityCard athleteId="player" />));
    expect(document.body.textContent).not.toMatch(/Без прыжков|Пропустить матч|Ирина В|Павел К/);
  }
});
