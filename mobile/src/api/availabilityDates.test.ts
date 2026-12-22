import { expect, test } from '@jest/globals';

import { displayDay, injuryDraft, maskDay, parseDay, parseInjuryDates } from './availabilityDates';

test('ручной ввод, вставка и удаление цифр без сдвига часового пояса', () => {
  let day = '';
  for (const digit of '09022026') day = maskDay(day + digit);
  expect(day).toBe('09.02.2026');
  expect(maskDay('09.02.2026')).toBe(day);
  expect(maskDay('09.02.')).toBe('09.02');
  expect(maskDay('')).toBe('');
  expect(parseDay(day)).toBe('2026-02-09');
  expect(displayDay('2026-02-09')).toBe(day);
});

test('некорректные и неполные даты не преобразуются в соседний день', () => {
  for (const invalid of ['31.04.2026', '29.02.2025', '12.13.2026', '10.05.20', '00.10.2026', '']) {
    expect(parseDay(invalid)).toBeNull();
  }
  expect(parseDay('29.02.2024')).toBe('2024-02-29');
});

test('прошлая травма и необязательные прогнозы сохраняются независимо от дня назначения', () => {
  const change = { injury_date: '2025-11-03', expected_return_date: '2027-02-01', surgery_date: '2027-01-03' };
  const draft = injuryDraft(change);
  const today = '2026-12-22';
  expect(parseInjuryDates(draft, today)).toEqual({ dates: change });
  expect(parseInjuryDates(injuryDraft(), today)).toEqual({ dates: {} });
  expect(parseInjuryDates({ ...draft, injury_date: '23.12.2026' }, today).error).toBe('futureInjury');
  expect(parseInjuryDates({ ...draft, surgery_date: '31.02.2026' }, today).error).toBe('invalidDay');
  for (const field of ['surgery_date', 'expected_return_date']) {
    expect(parseInjuryDates({ ...draft, [field]: '01.11.2025' }, today)).toEqual({ error: 'beforeInjury', field });
  }
});
