import { expect, test } from '@jest/globals';
import { historyBounds, lineSegments, visibleDays } from './wellnessHistory';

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

test('границы периода учитывают сегодняшнюю дату команды и начало 1970 года', () => {
  const today = '2027-01-03';
  expect(historyBounds(today, null)).toEqual({ minDate: '1970-01-01', maxDate: today });
  expect(historyBounds(today, today)).toEqual({ minDate: '2026-10-06', maxDate: today });
  expect(historyBounds(today, '1970-01-01')).toEqual({ minDate: '1970-01-01', maxDate: '1970-03-31' });
});

test('можно выбрать до 90 дней в обе стороны, включая 29 февраля', () => {
  expect(historyBounds('2026-12-18', '2024-03-01')).toEqual({
    minDate: '2023-12-03',
    maxDate: '2024-05-29',
  });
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
