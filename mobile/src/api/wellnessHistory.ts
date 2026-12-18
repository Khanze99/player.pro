export const metrics = ['sleep_quality', 'energy', 'soreness', 'stress', 'mood'] as const;
export type Metric = (typeof metrics)[number];
type Values = Record<Metric, number>;
export interface HistoryDay {
  date: string;
  submitted_at: string | null;
  values: Values | null;
  team_average: { values: Values; count: number } | null;
  events: { id: string; type: 'training' | 'match'; title: string | null; planned_start: string }[];
}
export interface WellnessHistory {
  timezone: string;
  today: string;
  date_from: string;
  date_to: string;
  days: HistoryDay[];
  cycle?: { period_days: string[] } | null;
}

export function visibleDays(data: WellnessHistory) {
  // Ответ также содержит дни перед матчем за пределами выбранного интервала.
  return data.days.filter((d) => d.date >= data.date_from && d.date <= data.date_to);
}

export type HistoryPeriod = { from: string; to: string };

// Сервер ограничивает период 90 календарными днями, включая обе границы.
// Сдвигаем ISO-даты без перехода в часовой пояс устройства.
export function historyBounds(today: string, anchor: string | null) {
  const earliest = '1970-01-01';
  if (!anchor) return { minDate: earliest, maxDate: today };
  const shift = (offset: number) => {
    const day = new Date(anchor + 'T12:00:00Z');
    day.setUTCDate(day.getUTCDate() + offset);
    return day.toISOString().slice(0, 10);
  };
  const first = shift(-89);
  const last = shift(89);
  return { minDate: first < earliest ? earliest : first, maxDate: last > today ? today : last };
}

export function lineSegments(values: (number | null)[]) {
  const lines: { index: number; value: number }[][] = [];
  values.forEach((value, index) => {
    if (value === null) return;
    if (index === 0 || values[index - 1] === null) lines.push([]);
    lines[lines.length - 1].push({ index, value });
  });
  return lines;
}
