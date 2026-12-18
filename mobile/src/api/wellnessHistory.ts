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

export function historyRange(end: string, count: number) {
  const day = new Date(end + 'T12:00:00Z');
  day.setUTCDate(day.getUTCDate() - count + 1);
  return { from: day.toISOString().slice(0, 10), to: end };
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
