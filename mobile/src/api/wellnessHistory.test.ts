import { expect, test } from '@jest/globals';
import { historyRange, lineSegments, visibleDays } from './wellnessHistory';

test('пропуски не соединяются и одиночные ответы остаются видимыми', () => {
  expect(lineSegments([null, 8, null, 2, 4, null])).toEqual([
    [{ index: 1, value: 8 }],
    [
      { index: 3, value: 2 },
      { index: 4, value: 4 },
    ],
  ]);
  expect(lineSegments([null, null])).toEqual([]);
});

test('период отсчитывается от даты команды включительно', () => {
  expect(historyRange('2027-01-03', 14)).toEqual({ from: '2026-12-21', to: '2027-01-03' });
  expect(historyRange('2024-03-01', 28).from).toBe('2024-02-03');
});

test('дни до начала периода из контекста матча скрыты', () => {
  const days = ['2026-12-10', '2026-12-11', '2026-12-12'].map((date) => ({
    date,
    submitted_at: null,
    values: null,
    events: [],
    team_average: null,
  }));
  expect(
    visibleDays({
      days,
      timezone: 'Europe/Moscow',
      today: '2026-12-12',
      date_from: '2026-12-11',
      date_to: '2026-12-12',
    }),
  ).toEqual(days.slice(1));
});
