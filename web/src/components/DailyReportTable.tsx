import Link from "next/link";

import { RestrictionTag } from "@/components/RestrictionTag";
import { AthleteAvatar } from "@/components/AthleteAvatar";
import { Tag } from "@/components/ui/Tag";
import { BirthdayBadge } from "@/components/BirthdayBadge";
import { reasonLabel } from "@/lib/reasons";
import { zoneFromNormalized } from "@/lib/wellness";
import { zoneColorVar } from "@/lib/zone";
import { commentAuthor } from "@/lib/teamRoles";
import type { ReadinessBreakdown, ReadinessComponent, SquadPlayer } from "@/types";

// Значения опроса за выбранный день с переходом к отчёту игрока.
const COLUMNS: { key: ReadinessComponent["key"]; label: string }[] = [
  { key: "sleep_quality", label: "Сон" },
  { key: "energy", label: "Энергия" },
  { key: "mood", label: "Настрой" },
  { key: "stress", label: "Стресс" },
  { key: "soreness", label: "Боль" },
];

const GRID = "grid-cols-[5px_minmax(180px,1.4fr)_repeat(5,58px)_58px_56px]";

// То же деление на риск/внимание, что и в backend/app/services/dashboard_service.py
// (_alerts) — раньше это был отдельный блок «у кого что не так», теперь те же
// причины видны прямо в строке, отдельный список не нужен.
function loadZoneTag(loadZone: SquadPlayer["load_zone"]): { label: string; color: string } | null {
  if (loadZone === "high_risk") return { label: reasonLabel.high_load, color: "var(--risk)" };
  if (loadZone === "overreaching") return { label: reasonLabel.rising_load, color: "var(--caution)" };
  if (loadZone === "undertraining") return { label: reasonLabel.undertraining, color: "var(--caution)" };
  return null;
}

interface Props {
  teamId: string;
  players: SquadPlayer[];
  breakdowns: Record<string, ReadinessBreakdown | null>;
  reportDay?: string;
}

export function DailyReportTable({ teamId, players, breakdowns, reportDay }: Props) {
  if (players.length === 0) {
    return <p className="text-[var(--text-muted)] py-8 text-center">В команде пока нет игроков.</p>;
  }

  return (
    <div className="min-w-[592px] border border-[var(--border)] bg-[var(--surface)]">
      <div className={`grid ${GRID} items-center text-[11px] text-[var(--text-faint)] uppercase tracking-wide border-b border-[var(--border)]`}>
        <div />
        <div className="px-3 py-2">Игрок</div>
        {COLUMNS.map((c) => (
          <div key={c.key} className="px-1 py-2 text-center">
            {c.label}
          </div>
        ))}
        <div className="px-1 py-2 text-center">Пульс</div>
        <div className="px-2 py-2 text-right">Балл</div>
      </div>

      {players.map((player) => {
        const breakdown = breakdowns[player.athlete_id];
        const byKey = new Map(breakdown?.components.map((c) => [c.key, c]));
        const stripeColor = zoneColorVar(player.readiness_zone);
        const loadTag = loadZoneTag(player.load_zone);
        const showRestrictions = !!player.restrictions?.length &&
          (player.availability === "modified" || player.availability === "unavailable");

        return (
          <Link
            key={player.athlete_id}
            href={`/teams/${teamId}/athletes/${player.athlete_id}${reportDay ? `?day=${reportDay}` : ""}`}
            prefetch={false}
            className={`grid ${GRID} items-stretch border-b border-[var(--border)] last:border-b-0 hover:bg-[var(--surface-muted)] transition-colors`}
          >
            <div className={showRestrictions ? "row-span-2" : undefined} style={{ backgroundColor: stripeColor }} />

            <div className="flex items-center gap-2 px-3 py-2 min-w-0">
              <AthleteAvatar athleteId={player.athlete_id} name={player.name} avatarUrl={player.avatar_url} />
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 min-w-0">
                  <p className="font-medium text-[var(--text)] truncate">{player.name || "Спортсмен"}</p>
                  {player.is_birthday && <BirthdayBadge label={!reportDay ? "Сегодня день рождения" : "День рождения"} />}
                </div>
                {player.daily_comments?.map((c, i) => (
                  <p key={i} className="mt-1 line-clamp-2 border-l-2 border-[var(--accent)] pl-2 text-xs [overflow-wrap:anywhere]">
                    <strong>{commentAuthor(c)}</strong> · {c.text}
                  </p>
                ))}
                {player.is_birthday && <p className="text-[11px] text-[var(--accent)]">{!reportDay ? "Сегодня день рождения" : "День рождения"}</p>}
                <div className="flex items-center gap-1.5 flex-wrap mt-0.5">
                  {!showRestrictions && <RestrictionTag restriction={player} />}
                  {player.position && (
                    <span className="text-[11px] text-[var(--text-faint)]">{player.position}</span>
                  )}
                  {!player.wellness_filled && <Tag color="var(--no-data)">{reasonLabel.no_survey}</Tag>}
                  {player.active_injury && <Tag color="var(--risk)">{reasonLabel.injury}</Tag>}
                  {player.on_period && <Tag color="var(--risk)">Месячные</Tag>}
                  {loadTag && <Tag color={loadTag.color}>{loadTag.label}</Tag>}
                </div>
              </div>
            </div>

            {COLUMNS.map((c) => {
              const comp = byKey.get(c.key);
              if (!comp) {
                return (
                  <div key={c.key} className="px-1 py-2 text-center text-sm text-[var(--text-faint)] tabular-nums">
                    —
                  </div>
                );
              }
              const zone = zoneFromNormalized(comp.normalized);
              const color = zoneColorVar(zone);
              return (
                <div
                  key={c.key}
                  className="px-1 py-2 text-center text-sm font-semibold tabular-nums"
                  style={{
                    color,
                    backgroundColor: zone === "red" ? "var(--risk-soft)" : undefined,
                  }}
                >
                  {comp.value}
                </div>
              );
            })}

            <div className="px-1 py-2 text-center">
              {player.hr_flag ? (
                <span
                  className="text-sm font-semibold tabular-nums"
                  style={{ color: "var(--caution)", backgroundColor: "var(--caution-soft)" }}
                >
                  ↑
                </span>
              ) : (
                <span className="text-sm text-[var(--text-faint)]">—</span>
              )}
            </div>

            <div className="px-2 py-2 text-right">
              <span className="text-base font-semibold tabular-nums" style={{ color: stripeColor }}>
                {player.readiness ?? "—"}
              </span>
            </div>
            {showRestrictions && (
              <div className="col-start-2 -col-end-1 min-w-0 px-3 pb-2">
                <RestrictionTag restriction={player} />
              </div>
            )}
          </Link>
        );
      })}
    </div>
  );
}
