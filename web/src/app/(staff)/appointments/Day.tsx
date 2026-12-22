"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, useTransition } from "react";
import type { OwnerSlot, ScheduleDay } from "@/types/appointments";
import { button, label, muted, primary, shift } from "./dates";

const field =
  "mt-1 block w-full bg-[var(--surface)] border border-[var(--border-strong)] rounded-lg px-3 py-2";
const minutes = (value: string) =>
  Number(value.slice(0, 2)) * 60 + Number(value.slice(3));
const clock = (value: number) =>
  [Math.floor(value / 60), value % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
function intervals(from: string, to: string, duration: number | null) {
  const size = minutes(to) - minutes(from);
  const step = duration ?? size;
  if (
    !from ||
    !to ||
    !Number.isInteger(step) ||
    step <= 0 ||
    size <= 0 ||
    size % step ||
    size / step > 144
  )
    return [];
  return Array.from({ length: size / step }, (_, i) => ({
    start: clock(minutes(from) + i * step),
    end: clock(minutes(from) + (i + 1) * step),
  }));
}

export default function Day({
  date,
  day,
}: {
  date: string;
  day: ScheduleDay;
}) {
  const router = useRouter();
  const [refreshing, startTransition] = useTransition();
  const [saving, setSaving] = useState(false);
  const pending = saving || refreshing;
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState(false);
  const [from, setFrom] = useState("10:00");
  const [to, setTo] = useState("11:00");
  const [split, setSplit] = useState(false);
  const [duration, setDuration] = useState("30");
  const [location, setLocation] = useState("");
  const [selected, setSelected] = useState(() => day.teams.map((t) => t.id));
  const [excluded, setExcluded] = useState<string[]>([]);
  const attempt = useRef<{ input: string; id: string } | null>(null);
  const fmt = new Intl.DateTimeFormat("ru-RU", {
    timeZone: day.timezone,
    hour: "2-digit",
    minute: "2-digit",
  });
  const time = (iso: string) => fmt.format(new Date(iso));
  const preview = intervals(from, to, split ? Number(duration) : null);
  const chosen = preview.filter((i) => !excluded.includes(i.start));
  const free = day.items.filter((i) => !i.booking_id && i.editable);
  const meetings = day.items.filter((i) => i.booking_id);
  const upcoming = meetings.filter((i) => i.editable);
  const canOpen =
    date >=
      new Intl.DateTimeFormat("sv-SE", { timeZone: day.timezone }).format(
        new Date(),
      );
  async function send(
    action: "publish" | "close" | "cancel",
    data: object,
    booking?: string,
  ) {
    if (pending) return;
    setSaving(true);
    setNotice("");
    const input = JSON.stringify({ action, data, booking });
    if (attempt.current?.input !== input)
      attempt.current = { input, id: crypto.randomUUID() };
    try {
      const res = await fetch("/api/appointments", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          booking,
          data: { ...data, request_id: attempt.current.id },
        }),
      });
      if (res.redirected) {
        router.refresh();
        return;
      }
      const body = await res.json();
      if (!res.ok) {
        setNotice(
          res.status === 409
            ? body.detail === "overlap"
              ? "Время пересекается с другим окном."
              : "Расписание изменилось. Проверьте время."
            : res.status === 422
              ? "Проверьте время и место встречи."
              : "Не удалось выполнить действие. Проверьте доступ и обновите страницу.",
        );
      } else {
        attempt.current = null;
        setNotice(
          body.skipped?.length
            ? `Пропущено окон после изменения расписания — ${body.skipped.length}. Проверьте записи.`
            : action === "publish"
              ? "Время открыто для записи."
              : action === "close"
                ? "Свободные окна закрыты."
                : "Запись отменена. Время закрыто.",
        );
        if (action === "publish") {
          setEditing(false);
          setExcluded([]);
        }
      }
      startTransition(() => router.refresh());
    } catch {
      setNotice(
        "Связь прервалась. Обновите расписание или повторите действие.",
      );
    } finally {
      setSaving(false);
    }
  }
  function close(items: OwnerSlot[]) {
    if (
      !window.confirm(
        items.length === 1
          ? "Закрыть свободное окно?"
          : `Закрыть свободные окна (${items.length})? Назначенные встречи сохранятся.`,
      )
    )
      return;
    void send("close", {
      slots: items.map(({ id, version }) => ({ id, version })),
    });
  }
  return (
    <>
      <Link
        className="text-sm text-[var(--accent)]"
        href={"/appointments?month=" + date.slice(0, 7)}
      >
        ← Мои приёмы
      </Link>
      <div className="flex items-center flex-wrap gap-3 justify-between my-5">
        <div>
          <h1 className="font-bold text-2xl first-letter:uppercase">
            {label(date, { weekday: "long", day: "numeric", month: "long" })}
          </h1>
          <p className={muted + " mt-1"}>
            {day.timezone} · Свободно {free.length} · Записано {meetings.length}
          </p>
        </div>
        <div className="flex gap-2">
          {[-1, 1].map((n) => (
            <Link
              className={button}
              key={n}
              aria-label={n === 1 ? "Следующий день" : "Предыдущий день"}
              href={"/appointments/" + shift(date, n)}
            >
              {n === 1 ? "→" : "←"}
            </Link>
          ))}
          {canOpen && (
            <button className={primary} onClick={() => setEditing(!editing)}>
              {editing ? "Свернуть" : "+ Открыть время"}
            </button>
          )}
        </div>
      </div>
      {notice && (
        <p
          role="status"
          className="p-3 mb-4 rounded-lg text-sm bg-[var(--accent-soft)]"
        >
          {notice}
        </p>
      )}
      {editing && canOpen && (
        <form
          className="p-5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4 mb-5 text-sm"
          onSubmit={(e) => {
            e.preventDefault();
            void send("publish", {
              date,
              location,
              intervals: chosen,
              team_ids: selected,
            });
          }}
        >
          <fieldset disabled={pending} className="space-y-4">
            <div className="grid gap-3 grid-cols-2 md:grid-cols-4">
              <label>
                Начало
                <input
                  required
                  type="time"
                  className={field}
                  value={from}
                  onChange={(e) => {
                    setFrom(e.target.value);
                    setExcluded([]);
                  }}
                />
              </label>
              <label>
                Конец
                <input
                  required
                  type="time"
                  className={field}
                  value={to}
                  onChange={(e) => {
                    setTo(e.target.value);
                    setExcluded([]);
                  }}
                />
              </label>
              <label className="col-span-2">
                Место встречи
                <input
                  className={field}
                  required
                  maxLength={160}
                  placeholder="Кабинет, зал или площадка"
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                />
              </label>
            </div>
            <div className="flex flex-wrap gap-4 items-center">
              <label>
                <input
                  type="checkbox"
                  checked={split}
                  onChange={(e) => {
                    setSplit(e.target.checked);
                    setExcluded([]);
                  }}
                />{" "}
                Разделить на окна
              </label>
              {split && (
                <label>
                  Минут на встречу{" "}
                  <input
                    type="number"
                    className="w-20 p-1 border rounded-md"
                    min="1"
                    required
                    value={duration}
                    onChange={(e) => {
                      setDuration(e.target.value);
                      setExcluded([]);
                    }}
                  />
                </label>
              )}
            </div>
            <fieldset className="flex flex-wrap gap-3">
              <legend className="mb-2 font-semibold">Кому доступно</legend>
              <label>
                <input
                  type="checkbox"
                  checked={day.teams.every((t) => selected.includes(t.id))}
                  onChange={(e) =>
                    setSelected(
                      e.target.checked ? day.teams.map((t) => t.id) : [],
                    )
                  }
                />{" "}
                Все мои команды
              </label>
              {day.teams.length > 1 &&
                day.teams.map((t) => (
                  <label key={t.id}>
                    <input
                      type="checkbox"
                      checked={selected.includes(t.id)}
                      onChange={(e) =>
                        setSelected(
                          e.target.checked
                            ? [...selected, t.id]
                            : selected.filter((id) => id !== t.id),
                        )
                      }
                    />{" "}
                    {t.name}
                  </label>
                ))}
            </fieldset>
            {preview.length ? (
              <div className="flex flex-wrap gap-2">
                {preview.map((i) => {
                  const skip = excluded.includes(i.start);
                  return (
                    <button
                      type="button"
                      className={
                        button +
                        (skip
                          ? " opacity-60 line-through"
                          : " text-[var(--accent)]")
                      }
                      key={i.start}
                      aria-pressed={!skip}
                      onClick={() =>
                        setExcluded(
                          skip
                            ? excluded.filter((a) => a !== i.start)
                            : [...excluded, i.start],
                        )
                      }
                    >
                      {i.start}–{i.end}
                    </button>
                  );
                })}
              </div>
            ) : (
              <p role="alert">
                Проверьте интервал. Он должен делиться на целое число встреч, до
                144 за раз.
              </p>
            )}
            {preview.length > 1 && (
              <p className={muted}>
                Нажмите на интервал, чтобы оставить перерыв.
              </p>
            )}
            <button
              className={primary}
              disabled={!chosen.length || !selected.length || !location.trim()}
            >
              Опубликовать · {chosen.length}
            </button>
          </fieldset>
        </form>
      )}
      {!day.items.length && (
        <div className="rounded-2xl border border-dashed border-[var(--border-strong)] text-center py-16">
          <h2 className="font-semibold">На этот день записей нет</h2>
          {canOpen && (
            <p className={muted + " mt-2"}>
              Откройте время, чтобы спортсмены могли записаться.
            </p>
          )}
        </div>
      )}
      <div className="space-y-2">
        {day.items.map((slot) => (
          <article
            key={slot.id}
            className="flex flex-wrap gap-4 items-center rounded-xl border border-[var(--border)] bg-[var(--surface)] px-4 py-4"
          >
            <span className="tabular-nums text-sm font-semibold">
              {time(slot.starts_at)} – {time(slot.ends_at)}
            </span>
            <div
              className="flex-1 min-w-44 border-l-4 pl-3"
              style={{
                borderColor: slot.booking_id
                  ? "var(--accent)"
                  : slot.editable
                    ? "var(--good)"
                    : "var(--border)",
              }}
            >
              <h2 className="font-semibold">
                {slot.booking_id
                  ? slot.athlete_name || "Спортсмен"
                  : slot.editable
                    ? "Свободно"
                    : "Время прошло"}
              </h2>
              <p className={muted + " break-words"}>
                {slot.location} ·{" "}
                {day.teams
                  .filter((t) => slot.team_ids.includes(t.id))
                  .map((t) => t.name)
                  .join(", ")}
              </p>
            </div>
            {slot.editable &&
              (slot.booking_id ? (
                <button
                  disabled={pending}
                  className={button + " text-[var(--risk)]"}
                  onClick={() => {
                    if (
                      slot.booking_id &&
                      window.confirm(
                        `Отменить запись на ${time(slot.starts_at)}? Спортсмен получит уведомление, а время закроется.`,
                      )
                    )
                      void send("cancel", {}, slot.booking_id);
                  }}
                >
                  Отменить запись
                </button>
              ) : (
                <button
                  className={button}
                  disabled={pending}
                  onClick={() => close([slot])}
                >
                  Закрыть окно
                </button>
              ))}
          </article>
        ))}
      </div>
      {free.length > 1 && (
        <div className="flex gap-4 items-center mt-5 flex-wrap">
          <button
            disabled={pending}
            className={button}
            onClick={() => close(free)}
          >
            Закрыть все свободные окна
          </button>
          <span className={muted}>Останется встреч · {upcoming.length}</span>
        </div>
      )}
    </>
  );
}
