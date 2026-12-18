/** @jest-environment jsdom */
import { afterEach, beforeEach, expect, jest, test } from '@jest/globals';
import { act, type ReactNode } from 'react';

import { HistoryPeriodPicker } from './HistoryPeriodPicker';

jest.mock('react-native', () => jest.requireActual('react-native-web'));
jest.mock('./Icons', () => ({ CalendarIcon: () => null, ChevronIcon: () => null }));
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: 'ru' } }),
}));
jest.mock('@/theme', () => {
  const tokens = jest.requireActual<typeof import('@/theme/tokens')>('@/theme/tokens');
  return {
    ...tokens,
    useTheme: () => tokens.defaultTheme,
    useStyles: (factory: (theme: typeof tokens.defaultTheme) => unknown) => factory(tokens.defaultTheme),
  };
});

type Root = { render(node: ReactNode): void; unmount(): void };
const { createRoot } = jest.requireActual<{ createRoot(node: HTMLElement): Root }>('react-dom/client');
const onChange = jest.fn();
let root: Root;
const button = (label: string) => document.querySelector<HTMLElement>(`[aria-label^="${label}"]`)!;
const tap = (label: string) => act(() => button(label).click());

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
  onChange.mockClear();
  root = createRoot(document.body.appendChild(document.createElement('div')));
  act(() => root.render(
    <HistoryPeriodPicker
      value={{ from: '2026-12-12', to: '2026-12-18' }}
      today="2026-12-18"
      loading={false}
      onChange={onChange}
    />,
  ));
  tap('trend.chooseDates');
});

afterEach(() => {
  act(() => root.unmount());
  document.body.replaceChildren();
});

test('выбор в обратном порядке через границу месяца отправляет один запрос', () => {
  expect(button('2026-12-19').getAttribute('aria-disabled')).toBe('true');
  tap('2026-12-15');
  tap('calendar.previousMonth');
  expect(onChange).not.toHaveBeenCalled();
  tap('2026-11-30');
  expect(onChange).toHaveBeenCalledTimes(1);
  expect(onChange).toHaveBeenCalledWith({ from: '2026-11-30', to: '2026-12-15' });
  expect(button('calendar.previousMonth')).toBeNull();
});

test('отмена сбрасывает первую дату, повторный выбор одной даты показывает один день', () => {
  tap('2026-12-04');
  tap('trend.chooseDates');
  tap('trend.chooseDates');
  tap('2026-12-06');
  expect(onChange).not.toHaveBeenCalled();
  tap('2026-12-06');
  expect(onChange).toHaveBeenCalledWith({ from: '2026-12-06', to: '2026-12-06' });
});

test('календарь разрешает ровно 90 дней и блокирует более длинный период', () => {
  tap('2026-12-18');
  for (let i = 0; i < 3; i++) tap('calendar.previousMonth');
  expect(button('calendar.previousMonth').getAttribute('aria-disabled')).toBe('true');
  expect(button('2026-09-19').getAttribute('aria-disabled')).toBe('true');
  tap('2026-09-20');
  expect(onChange).toHaveBeenCalledWith({ from: '2026-09-20', to: '2026-12-18' });
});
