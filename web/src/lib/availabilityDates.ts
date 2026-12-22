export const injuryFields = ['injury_date', 'expected_return_date', 'surgery_date'] as const;
export type InjuryField = (typeof injuryFields)[number];
export type InjuryDates = Partial<Record<InjuryField, string | null>>;

export function displayDay(iso?: string | null) {
  return iso ? iso.split('-').reverse().join('.') : '';
}

export function maskDay(value: string) {
  const digits = value.replace(/\D/g, '').slice(0, 8);
  return [digits.slice(0, 2), digits.slice(2, 4), digits.slice(4)].filter(Boolean).join('.');
}

export function parseDay(text: string) {
  if (!/^\d{2}\.\d{2}\.\d{4}$/.test(text)) return null;
  const iso = text.split('.').reverse().join('-');
  const day = new Date(iso + 'T00:00:00Z');
  return !iso.startsWith('0000') && Number.isFinite(day.getTime()) && day.toISOString().slice(0, 10) === iso
    ? iso : null;
}

export function injuryDraft(change?: InjuryDates | null) {
  return {
    injury_date: displayDay(change?.injury_date),
    expected_return_date: displayDay(change?.expected_return_date),
    surgery_date: displayDay(change?.surgery_date),
  };
}

export function parseInjuryDates(draft: Record<InjuryField, string>, today: string) {
  const dates: InjuryDates = {};
  for (const field of injuryFields) {
    if (!draft[field]) continue;
    const iso = parseDay(draft[field]);
    if (!iso) return { error: 'invalidDay', field } as const;
    if (field === 'injury_date' && iso > today) return { error: 'futureInjury', field } as const;
    if (dates.injury_date && iso < dates.injury_date) return { error: 'beforeInjury', field } as const;
    dates[field] = iso;
  }
  return { dates } as const;
}
