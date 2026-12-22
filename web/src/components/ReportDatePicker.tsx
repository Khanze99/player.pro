"use client";

import { usePathname, useRouter } from "next/navigation";
import { useTransition } from "react";

import { FIRST_REPORT_DAY, shiftDay, validReportDay } from "@/lib/reportDay";

const arrow = "size-9 grid place-items-center text-[var(--text)] hover:bg-[var(--surface-muted)] disabled:opacity-30 disabled:pointer-events-none";

export function ReportDatePicker({ day, today }: { day: string; today: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const [pending, startTransition] = useTransition();

  function go(date: string) {
    if (!validReportDay(date) || date > today || date === day) return;
    startTransition(() => router.push(date === today ? pathname : `${pathname}?day=${date}`, { scroll: false }));
  }

  return (
    <fieldset disabled={pending} aria-busy={pending} className="flex items-center gap-2 disabled:opacity-60">
      <legend className="sr-only">День отчёта</legend>
      <div className="flex items-center rounded-md border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
        <button type="button" className={arrow} aria-label="Предыдущий день" disabled={day <= FIRST_REPORT_DAY} onClick={() => go(shiftDay(day, -1))}>
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="m10 3-5 5 5 5" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
        </button>
        <input
          type="date"
          aria-label="Дата отчёта"
          className="[[data-theme=dark]_&]:[color-scheme:dark] h-9 px-2 border-x border-[var(--border)] text-sm font-medium tabular-nums text-[var(--text)]"
          min={FIRST_REPORT_DAY}
          max={today}
          value={day}
          onChange={(event) => go(event.target.value)}
        />
        <button type="button" className={arrow} aria-label="Следующий день" disabled={day >= today} onClick={() => go(shiftDay(day, 1))}>
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="m6 3 5 5-5 5" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
        </button>
      </div>
      <button
        type="button" disabled={day === today} onClick={() => go(today)}
        className="h-9 px-3 rounded-md text-sm font-medium text-[var(--accent)] hover:bg-[var(--surface-muted)] disabled:text-[var(--text-faint)]"
      >
        Сегодня
      </button>
    </fieldset>
  );
}
