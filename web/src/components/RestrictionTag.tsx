import type { SquadPlayer } from "@/types";

export type Restriction = Pick<SquadPlayer, "availability" | "icd10_code" | "restrictions">;

function tint(limited: boolean) {
  return limited
    ? { color: "var(--caution)", backgroundColor: "var(--caution-soft)" }
    : { color: "var(--risk)", backgroundColor: "var(--risk-soft)" };
}

const badge = "inline-flex shrink-0 rounded px-1.5 py-0.5 text-[11px] leading-4 font-semibold";

export function RestrictionTag({ restriction }: { restriction?: Restriction }) {
  const status = restriction?.availability;
  if (status !== "modified" && status !== "unavailable") return null;
  const limited = status === "modified";
  const label = limited ? "Ограничен" : "Недоступен";
  const code = restriction?.icd10_code;
  if (!restriction?.restrictions?.length) {
    return (
      <span title={code ? label : undefined} className={badge} style={tint(limited)}>
        {code ? <><span className="sr-only">{label} </span>{code}</> : label}
      </span>
    );
  }
  return (
    <span className="grid min-w-0 gap-1">
      {restriction.restrictions.map(item => {
        const medical = item.direction === "medical";
        const source = medical ? "Медштаб" : "Тренер";
        const currentCode = medical ? code : null;
        const reason = item.comment?.trim() || "";
        const statusLabel = item.status === "modified" ? "Ограничен" : "Недоступен";
        return (
          <span key={item.direction} className="flex items-center gap-2 min-w-0 text-xs" title={[statusLabel, reason].filter(Boolean).join(" · ")}>
            <span className={badge} style={tint(item.status === "modified")}>
              {source}{currentCode && ` · ${currentCode}`}
              {(reason || currentCode) && <span className="sr-only"> · {statusLabel}</span>}
            </span>
            {(reason || !currentCode) && <span className="min-w-0 line-clamp-2 [overflow-wrap:anywhere] text-[var(--text)]">{reason || statusLabel}</span>}
          </span>
        );
      })}
    </span>
  );
}
