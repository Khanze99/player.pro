export const atNoon = (iso: string) => new Date(iso + "T12:00:00Z");
export function shift(iso: string, days: number, months = 0) {
  const date = atNoon(iso);
  date.setUTCMonth(date.getUTCMonth() + months);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}
export function label(iso: string, options: Intl.DateTimeFormatOptions) {
  return atNoon(iso).toLocaleDateString("ru-RU", {
    ...options,
    timeZone: "UTC",
  });
}
export const button =
  "inline-flex items-center justify-center px-3 py-2 rounded-lg text-sm font-medium border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-muted)] disabled:opacity-50";
export const primary =
  "inline-flex items-center justify-center px-4 py-2 rounded-lg text-sm font-semibold text-white bg-[var(--accent)] hover:bg-[var(--accent-hover)] disabled:opacity-50";
export const muted = "text-sm text-[var(--text-muted)]";
