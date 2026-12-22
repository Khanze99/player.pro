import { expect, it } from '@jest/globals';
import { clubDay, visitDate, visitTime } from './appointmentDates';

it('uses the club date across midnight and year boundaries', () => {
  const iso = '2026-12-31T21:15:00Z';
  expect(clubDay(iso, 'Europe/Moscow')).toBe('2027-01-01');
  expect(clubDay(iso, 'America/Chicago')).toBe('2026-12-31');
  expect(visitTime(iso, 'Europe/Moscow', 'ru')).toBe('00:15');
});

it('shows the same club day on the time screen and confirmation', () => {
  const localDay = '2026-12-21';
  const instant = '2026-12-20T22:30:00Z';
  expect(clubDay(instant, 'Europe/Moscow')).toBe(localDay);
  for (const locale of ['ru', 'en', 'es']) {
    expect(visitDate(instant, 'Europe/Moscow', locale)).toBe(
      visitDate(localDay + 'T12:00:00Z', 'UTC', locale),
    );
  }
});
