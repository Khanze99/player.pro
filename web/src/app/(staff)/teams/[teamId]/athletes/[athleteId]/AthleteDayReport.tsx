import { DailyComments } from "@/components/DailyComments";
import Link from "next/link";
import { notFound } from "next/navigation";

import { AthleteAvatar } from "@/components/AthleteAvatar";
import { DayDetailPanel } from "@/components/DayDetailPanel";
import { ReadinessBreakdownPanel } from "@/components/ReadinessBreakdownPanel";
import { ReportDatePicker } from "@/components/ReportDatePicker";
import { RestrictionTag } from "@/components/RestrictionTag";
import { RpeHistoryTable } from "@/components/RpeHistoryTable";
import { Card } from "@/components/ui/Card";
import { api, ApiError } from "@/lib/api";
import { reportSquad } from "@/lib/reportSquad";

export async function AthleteDayReport({ teamId, athleteId, token, day: requestedDay }: {
  teamId: string;
  athleteId: string;
  token: string;
  day: string | string[];
}) {
  const profile = `/teams/${teamId}/athletes/${athleteId}`;
  const squad = await reportSquad(teamId, token, requestedDay, profile).catch((error) => {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  });
  const player = squad.players.find((p) => p.athlete_id === athleteId);
  if (!player) notFound();

  const day = squad.date;
  const [wellness, rpe] = await Promise.all([
    api.wellnessHistory(athleteId, token, { day }),
    api.rpeHistory(athleteId, token, { day }),
  ]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap justify-between gap-3 text-sm text-[var(--accent)]">
        <Link href={`/teams/${teamId}?day=${day}`}>← К составу</Link>
        <Link href={profile}>Профиль спортсмена →</Link>
      </div>
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <AthleteAvatar athleteId={athleteId} name={player.name} avatarUrl={player.avatar_url} />
          <h1 className="text-xl font-semibold text-[var(--text)]">{player.name || "Спортсмен"}</h1>
        </div>
        <ReportDatePicker day={day} today={squad.today} />
      </header>
      <RestrictionTag restriction={player} />
      {player?.daily_comments && (
        <DailyComments key={`${teamId}-${athleteId}-${squad.date}`} teamId={teamId}
          athleteId={athleteId} day={squad.date} comments={player.daily_comments} />
      )}
      <DayDetailPanel key={`wellness-${day}`} entries={wellness} initialDate={day} />
      {wellness.length > 0 && (
        <ReadinessBreakdownPanel key={`breakdown-${day}`} athleteId={athleteId} latestDate={day} dayOnly />
      )}
      <Card>
        <h2 className="font-medium text-[var(--text)] mb-3">RPE после нагрузки</h2>
        <RpeHistoryTable entries={rpe} />
      </Card>
    </div>
  );
}
