import Link from "next/link";

import { DailyReportTable } from "@/components/DailyReportTable";
import { ReportDatePicker } from "@/components/ReportDatePicker";
import { TeamSummaryPanel } from "@/components/TeamSummaryPanel";
import { api } from "@/lib/api";
import { reportSquad, type ReportSearchParams } from "@/lib/reportSquad";
import { requireSession } from "@/lib/session";
import type { ReadinessBreakdown } from "@/types";

export default async function TeamPage({ params, searchParams }: {
  params: Promise<{ teamId: string }>;
  searchParams: Promise<ReportSearchParams>;
}) {
  const { teamId } = await params;
  const { token, user } = await requireSession();

  const squad = await reportSquad(teamId, token, (await searchParams).day, `/teams/${teamId}`);

  // Разбивка по каждому игроку за выбранный день — тот же эндпоинт, что у отчёта по
  // игроку (analytics/*/readiness-breakdown), просто дёргаем его на весь состав
  // разом: новый бэкенд-эндпоинт под плотную таблицу не заводим.
  const [summary, breakdownEntries] = await Promise.all([
    api.teamSummary(teamId, token, squad.date),
    Promise.all(
      squad.players.map(
        async (p) => [p.athlete_id, await api.readinessBreakdown(p.athlete_id, squad.date, token)] as const,
      ),
    ),
  ]);
  const breakdowns: Record<string, ReadinessBreakdown | null> = Object.fromEntries(breakdownEntries);

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs text-[var(--text-faint)] uppercase tracking-wide">{summary.team_name}</p>
          <h1 className="text-xl font-semibold text-[var(--text)]">Ежедневный отчёт</h1>
        </div>
        <div className="flex items-center gap-4">
          {user.role === "admin" && (
            <Link
              href={`/teams/${teamId}/roster`}
              className="text-sm text-[var(--accent)] hover:text-[var(--accent-hover)]"
            >
              Состав и переводы
            </Link>
          )}
          <Link href="/teams" className="text-sm text-[var(--accent)] hover:text-[var(--accent-hover)]">
            Сменить команду
          </Link>
        </div>
      </div>

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <ReportDatePicker day={squad.date} today={squad.today} />
          <p className="text-sm text-[var(--text-muted)]">
            Заполнили опрос · {summary.wellness.filled} из {summary.wellness.total}
          </p>
        </div>
        <div className="overflow-x-auto">
          <DailyReportTable
            teamId={teamId}
            players={squad.players}
            breakdowns={breakdowns}
            reportDay={squad.date === squad.today ? undefined : squad.date}
          />
        </div>
      </section>

      <TeamSummaryPanel summary={summary} />
    </div>
  );
}
