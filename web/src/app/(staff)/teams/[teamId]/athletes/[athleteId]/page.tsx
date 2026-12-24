import { DailyComments } from "@/components/DailyComments";
import Link from "next/link";
import { notFound } from "next/navigation";

import { AthleteAvatar } from "@/components/AthleteAvatar";
import { AvailabilityCard } from "@/components/AvailabilityCard";
import { CycleCard } from "@/components/CycleCard";
import { DayDetailPanel } from "@/components/DayDetailPanel";
import { LoadChart, ReadinessTrendChart, WeightCard } from "@/components/LoadChart";
import { MedicalExamsCard } from "@/components/MedicalExamsCard";
import { ReadinessBreakdownPanel } from "@/components/ReadinessBreakdownPanel";
import { RpeHistoryTable } from "@/components/RpeHistoryTable";
import { Card } from "@/components/ui/Card";
import { WellnessHistoryPanel } from "@/components/WellnessHistoryPanel";
import { WellnessHistoryTable } from "@/components/WellnessHistoryTable";
import { api, ApiError } from "@/lib/api";
import type { ReportSearchParams } from "@/lib/reportSquad";
import { requireSession } from "@/lib/session";
import { MEDICAL_ROLES } from "@/lib/teamRoles";
import { zoneColorVar } from "@/lib/zone";
import type {
  AthleteProfile,
  CycleStaffView,
  DailyMetric,
  MedicalExams,
  Me,
  RpeEntry,
  SquadStatus,
  WeightGoal,
  WellnessEntry,
} from "@/types";

import { AthleteDayReport } from "./AthleteDayReport";

const HISTORY_DAYS = 90;

export default async function AthletePage({
  params,
  searchParams,
}: {
  searchParams: Promise<ReportSearchParams>;
  params: Promise<{ teamId: string; athleteId: string }>;
}) {
  const { teamId, athleteId } = await params;
  const { token } = await requireSession();

  const { day } = await searchParams;
  if (day !== undefined) {
    return <AthleteDayReport teamId={teamId} athleteId={athleteId} token={token} day={day} />;
  }

  // Имя/позиция игрока — из той же строки Squad Status, отдельного /users/{id}
  // эндпоинта на бэкенде для этого нет, а дублировать его ради ярлыка не нужно.
  let squad: SquadStatus;
  let metrics: DailyMetric[];
  let wellnessHistory: WellnessEntry[];
  let rpeHistory: RpeEntry[];
  let medicalExams: MedicalExams;
  let me: Me;
  let cycleState: CycleStaffView | null;
  let profile: AthleteProfile | null;
  let weightGoal: WeightGoal | null;
  try {
    [squad, metrics, wellnessHistory, rpeHistory, medicalExams, me, cycleState, profile, weightGoal] =
      await Promise.all([
        api.squadStatus(teamId, token),
        api.athleteMetrics(athleteId, token, 28),
        api.wellnessHistory(athleteId, token, HISTORY_DAYS),
        api.rpeHistory(athleteId, token, HISTORY_DAYS),
        api.medicalExams(athleteId, token),
        api.me(token),
        api.cycleAthleteState(athleteId, token),
        api.athleteProfile(athleteId, token),
        api.athleteWeightGoal(athleteId, token),
      ]);
  } catch (err) {
    // Игрок мог быть удалён/выведен из состава (или ссылка просто устарела —
    // напр. после пересидирования демо-данных, ID меняются) — вежливое 404,
    // а не необработанное падение страницы.
    if (err instanceof ApiError && err.status === 404) notFound();
    throw err;
  }
  const player = squad.players.find((p) => p.athlete_id === athleteId);
  const latestWithReadiness = [...metrics].reverse().find((m) => m.readiness !== null);
  const canEditMedicalExams = me.teams.some((t) => t.team_id === teamId && MEDICAL_ROLES.has(t.team_role));

  return (
    <div className="space-y-6">
      <header>
        <Link href={`/teams/${teamId}`} className="text-sm text-[var(--accent)] hover:text-[var(--accent-hover)]">
          ← К составу
        </Link>
        <div className="mt-3 flex items-center gap-5">
          {player && (
            <AthleteAvatar
              key={athleteId}
              profile
              athleteId={athleteId}
              name={player.name}
              avatarUrl={player.avatar_url}
              editTeamId={squad.can_upload_avatars ? teamId : undefined}
            />
          )}
          <div className="min-w-0 flex-1">
            <h1 className="break-words text-xl font-semibold text-[var(--text)]">{player?.name || "Игрок"}</h1>
            {player?.position && <p className="text-sm text-[var(--text-muted)]">{player.position}</p>}
            <Link
              href={`/teams/${teamId}/athletes/${athleteId}/stats`}
              className="text-xs text-[var(--accent)] hover:text-[var(--accent-hover)] mt-1 inline-block"
            >
              Паспорт игрока — статистика по сезонам →
            </Link>
          </div>
          {player && (
            <div className="text-right">
              <p className="text-3xl font-semibold" style={{ color: zoneColorVar(player.readiness_zone) }}>
                {player.readiness ?? "—"}
              </p>
              <p className="text-xs text-[var(--text-faint)]">готовность сегодня</p>
            </div>
          )}
        </div>
      </header>

      <AvailabilityCard key={athleteId} athleteId={athleteId} />
      {player?.daily_comments && (
        <DailyComments key={`${teamId}-${athleteId}-${squad.date}`} teamId={teamId}
          athleteId={athleteId} day={squad.date} comments={player.daily_comments} />
      )}

      <WellnessHistoryPanel key={`${teamId}-${athleteId}`} teamId={teamId} athleteId={athleteId} />

      <MedicalExamsCard athleteId={athleteId} data={medicalExams} canEdit={canEditMedicalExams} />

      <div className="grid gap-6 lg:grid-cols-2">
        <LoadChart metrics={metrics} />
        <ReadinessTrendChart metrics={metrics} />
        <WeightCard profile={profile} wellness={wellnessHistory} goal={weightGoal} />
      </div>

      <ReadinessBreakdownPanel athleteId={athleteId} latestDate={latestWithReadiness?.date ?? null} />

      <CycleCard data={cycleState} />

      <DayDetailPanel entries={wellnessHistory} initialDate={latestWithReadiness?.date ?? null} />

      <div>
        <h2 className="font-medium text-[var(--text)] mb-3">История записей · {HISTORY_DAYS} дн.</h2>
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <h3 className="text-sm text-[var(--text-muted)] mb-2">Утренний опрос</h3>
            <WellnessHistoryTable entries={wellnessHistory} />
          </Card>
          <Card>
            <h3 className="text-sm text-[var(--text-muted)] mb-2">RPE после нагрузки</h3>
            <RpeHistoryTable entries={rpeHistory} />
          </Card>
        </div>
      </div>
    </div>
  );
}
