import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { requireSession } from "@/lib/session";
import { atNoon, button, label, muted, shift } from "./dates";
import Refresh from "./Refresh";

export default async function Appointments({
  searchParams,
}: {
  searchParams: Promise<{ month?: string }>;
}) {
  const { token } = await requireSession();
  const { month } = await searchParams;
  const data = await api.scheduleMonth(token, month).catch((e) => {
    if (e instanceof ApiError && [403, 422].includes(e.status)) notFound();
    throw e;
  });
  const first = data.month + "-01";
  const offset = (atNoon(first).getUTCDay() + 6) % 7;
  const length = atNoon(shift(first, -1, 1)).getUTCDate();
  const href = (step: number) =>
    "/appointments?month=" + shift(first, 0, step).slice(0, 7);
  return (
    <>
      <Refresh />
      <h1 className="text-2xl font-bold">Мои приёмы</h1>
      <p className={muted + " mt-1"}>
        Выберите день, чтобы открыть время или посмотреть записи ·{" "}
        {data.timezone}
      </p>
      <div className="flex items-center justify-between flex-wrap gap-3 mt-7 mb-4">
        <h2 className="text-xl font-semibold first-letter:uppercase">
          {label(first, { month: "long", year: "numeric" })}
        </h2>
        <div className="flex gap-2">
          <Link
            className={button}
            href={href(-1)}
            aria-label="Предыдущий месяц"
          >
            ←
          </Link>
          <Link className={button} href="/appointments">
            Сегодня
          </Link>
          <Link className={button} href={href(1)} aria-label="Следующий месяц">
            →
          </Link>
        </div>
      </div>
      <div className="overflow-x-auto rounded-2xl border border-[var(--border)]">
        <div className="grid grid-cols-7 min-w-[630px] gap-px bg-[var(--border)]">
          {["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"].map((d) => (
            <div
              key={d}
              className={muted + " text-center py-2 bg-[var(--surface-muted)]"}
            >
              {d}
            </div>
          ))}
          {Array.from(
            { length: Math.ceil((offset + length) / 7) * 7 },
            (_, i) => {
              const day = shift(first, i - offset);
              const counts = data.days[day];
              if (!day.startsWith(data.month))
                return <div key={day} className="bg-[var(--bg)]" />;
              return (
                <Link
                  key={day}
                  href={`/appointments/${day}`}
                  aria-current={day === data.today ? "date" : undefined}
                  className="bg-[var(--surface)] p-2 min-h-28 hover:bg-[var(--surface-muted)] focus-visible:ring-inset focus-visible:ring-2"
                >
                  <span
                    className={
                      "inline-grid place-items-center size-7 rounded-full text-sm font-semibold " +
                      (day === data.today
                        ? "bg-[var(--accent)] text-white"
                        : day < data.today
                          ? "text-[var(--text-faint)]"
                          : "")
                    }
                  >
                    {i - offset + 1}
                  </span>
                  {!!counts?.available && (
                    <div className="mt-1 px-2 py-1 text-xs rounded-md bg-[var(--good-soft)] text-[var(--good)]">
                      Свободно {counts.available}
                    </div>
                  )}
                  {!!counts?.booked && (
                    <div className="mt-1 px-2 py-1 text-xs rounded-md bg-[var(--accent-soft)] text-[var(--accent)]">
                      Записано {counts.booked}
                    </div>
                  )}
                </Link>
              );
            },
          )}
        </div>
      </div>
    </>
  );
}
