"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { Card } from "@/components/ui/Card";
import { displayDay, injuryDraft, injuryFields, maskDay, parseDay, parseInjuryDates } from "@/lib/availabilityDates";
import { findInjuryCodes } from "@/lib/injuryCodes";
import type { AvailabilityDirection, AvailabilityNotes, AvailabilitySaved, AvailabilityState, AvailabilityStatus, InjuryCode } from "@/types/availability";

import styles from "./AvailabilityCard.module.css";

const labels: Record<AvailabilityStatus, string> = { full: "Без ограничений", modified: "С ограничениями", unavailable: "Недоступен" };
const directions: Record<AvailabilityDirection, string> = { medical: "Медштаб", coaching: "Тренер" };
const statusHints: Record<AvailabilityStatus, string> = {
  full: "Полное участие в нагрузке",
  modified: "Участие с ограничениями",
  unavailable: "Без участия в нагрузке",
};
const marks: Record<AvailabilityStatus, string> = { full: "✓", modified: "!", unavailable: "−" };
const dateLabels = {
  injury_date: "Дата травмы",
  expected_return_date: "Предварительная дата возобновления тренировок",
  surgery_date: "Возможная дата операции",
};
type AvailabilityDraft = ReturnType<typeof injuryDraft> & {
  status: AvailabilityStatus; day: string; comment: string; note: string;
};

const iconPaths = {
  calendar: "M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2M7 3v4m10-4v4M3 10h18M7 14h2m4 0h2m-8 3h2",
  edit: "M15 5l4 4M4 20l5-1L21 7a2.8 2.8 0 0 0-4-4L5 15z",
  medical: "M9 3h6v6h6v6h-6v6H9v-6H3V9h6z",
  staff: "M12 8a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0M2 20v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1M16 5a3 3 0 0 1 0 6m2 3a5 5 0 0 1 4 5v1",
};

function ProtocolIcon({ name }: { name: keyof typeof iconPaths }) {
  return <svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
    <path d={iconPaths[name]} />
  </svg>;
}

function restrictionSource(state: AvailabilityState): string | null {
  const medical = state.medical?.status === "modified" || state.medical?.status === "unavailable";
  const coaching = state.coaching?.status === "modified" || state.coaching?.status === "unavailable";
  if (medical && coaching) return "Ограничения медштаба и тренера";
  if (medical) return "Ограничение медштаба";
  if (coaching) return "Ограничение тренера";
  return null;
}

function StatusBadge({ status }: { status: AvailabilityStatus | null }) {
  return <span className={`${styles.badge} ${styles.tone}`} data-tone={status ?? "unknown"}>
    <span className={styles.mark} aria-hidden="true">{status ? marks[status] : "−"}</span>
    {status ? labels[status] : "Нет данных"}
  </span>;
}

class RequestError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { ...init, cache: "no-store" });
  const body = await response.json();
  if (!response.ok) throw new RequestError(response.status, typeof body.detail === "string" ? body.detail : "Не удалось сохранить");
  return body as T;
}

export function AvailabilityCard({ athleteId }: { athleteId: string }) {
  const router = useRouter();
  const url = `/api/athletes/${athleteId}/availability`;
  const [state, setState] = useState<AvailabilityState | null>(null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<AvailabilityDirection | null>(null);

  const [notice, setNotice] = useState("");
  const load = useCallback(async () => {
    setError("");
    try { setState(await request<AvailabilityState>(url)); }
    catch (err) { setState(null); setError(err instanceof Error ? err.message : "Ошибка загрузки"); }
  }, [url]);
  useEffect(() => {
    let active = true;
    request<AvailabilityState>(url).then(
      value => { if (active) setState(value); },
      err => { if (active) setError(err instanceof Error ? err.message : "Ошибка загрузки"); },
    );
    return () => { active = false; };
  }, [url]);


  return <Card className={styles.card}>
    <h2 className={styles.title}>Доступность</h2>
    {error && <div role="alert" className={styles.error}>
      <p>{error}</p>
      <button type="button" className={styles.secondary} onClick={() => void load()}>Повторить</button>
    </div>}
    {!state && !error && <p className={styles.hint}>Загрузка…</p>}
    {state && <>
      <div className={styles.summary}>
        <div className={styles.statusSummary}>
          <StatusBadge status={state.status} />
          {state.status !== "full" && restrictionSource(state) && <p className={styles.hint}>{restrictionSource(state)}</p>}
          {(["medical", "coaching"] as const).map(direction => {
            const current = state[direction];
            if (!current || current.status === "full") return null;
            const change = state.can_view_details ? current.change : null;
            const comment = change?.comment?.trim();
            const author = change?.actor_name;
            return <div key={direction} className={`${styles.restriction} ${styles.tone}`} data-tone={current.status}>
              <p className={styles.hint}>
                <strong>{directions[direction]}</strong>
                {author && author !== "—" ? ` · ${author}` : ""} · с {displayDay(current.effective_from)}
              </p>
              {comment && <p className={styles.reason}>{comment}</p>}
            </div>;
          })}
          {state.can_view_details && injuryFields.map(field => {
            const value = state.medical?.change?.[field];
            return value ? <p key={field} className={styles.hint}>
              {dateLabels[field]} · <time dateTime={value}>{displayDay(value)}</time>
            </p> : null;
          })}
        </div>
        {state.editable_directions.length > 0 && <button
          type="button"
          className={styles.primary}
          disabled={editing !== null}
          onClick={() => { setEditing(state.editable_directions[0]); setNotice(""); }}
        >Изменить статус <span aria-hidden="true">→</span></button>}
      </div>
      {notice && <p role="status" className={styles.notice}>{notice}</p>}
      {editing && <AvailabilityForm key={athleteId} state={state} direction={editing} onDirectionChange={setEditing} url={url} onCancel={() => setEditing(null)} onRefreshed={setState} onSaved={saved => {
        setState(saved.state); setEditing(null);
        setNotice(`Сохранено. Итоговая доступность: ${saved.state.status ? labels[saved.state.status] : "—"}. Ограничения другого направления не изменены.`);
        router.refresh();
      }} />}
    </>}
  </Card>;
}

function AvailabilityForm({ state, direction, onDirectionChange, url, onCancel, onRefreshed, onSaved }: { state: AvailabilityState; direction: AvailabilityDirection; onDirectionChange: (direction: AvailabilityDirection) => void; url: string; onCancel: () => void; onRefreshed: (state: AvailabilityState) => void; onSaved: (saved: AvailabilitySaved) => void }) {
  const [version, setVersion] = useState(state.version);
  const [conflict, setConflict] = useState(false);
  const [drafts, setDrafts] = useState<Record<AvailabilityDirection, AvailabilityDraft>>(() => ({
    medical: { status: state.medical?.status ?? "full", day: displayDay(state.today), comment: "", note: "", ...injuryDraft(state.medical?.change) },
    coaching: { status: state.coaching?.status ?? "full", day: displayDay(state.today), comment: "", note: "", ...injuryDraft() },
  }));
  const { status, day, comment, note } = drafts[direction];
  const showDiagnosis = direction === "medical" && state.can_write_diagnosis;
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(8);
  const [diagnosis, setDiagnosis] = useState<InjuryCode | null>(null);
  const [editingCode, setEditingCode] = useState(false);
  function selectDiagnosis(item: InjuryCode | null) {
    setDiagnosis(item);
    setEditingCode(false);
    setQuery("");
    setLimit(8);
    setError("");
  }
  const [catalog, setCatalog] = useState<InjuryCode[] | null>(null);
  const [codesError, setCodesError] = useState(false);
  const [current, setCurrent] = useState<AvailabilityNotes["current"]>(null);
  const changeId = state.medical?.change?.id;
  const previous = current && current.change_id === changeId ? current.icd10 : null;
  const searching = showDiagnosis && query.trim().length >= 2;
  const matches = findInjuryCodes(catalog ?? [], query);
  useEffect(() => {
    if (!searching || catalog || codesError) return;
    let active = true;
    request<InjuryCode[]>(url + "?part=codes").then(
      result => { if (active) setCatalog(result); },
      () => { if (active) setCodesError(true); },
    );
    return () => { active = false; };
  }, [searching, catalog, codesError, url]);
  useEffect(() => {
    if (!showDiagnosis || !changeId) return;
    let active = true;
    request<AvailabilityNotes>(url + "?part=notes").then(
      result => { if (active) setCurrent(result.current); },
      () => { if (active) setCurrent(null); },
    );
    return () => { active = false; };
  }, [showDiagnosis, changeId, url]);
  const showDates = direction === "medical" && status !== "full";
  const date = parseDay(day);
  const lastChange = state[direction]?.change;
  const updateDraft = (patch: Partial<AvailabilityDraft>) => setDrafts(previous => ({ ...previous, [direction]: { ...previous[direction], ...patch } }));
  const otherDirection = direction === "medical" ? "coaching" : "medical";
  const otherRestricted = state[otherDirection]?.status === "modified" || state[otherDirection]?.status === "unavailable";
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const retry = useRef({ signature: "", id: "" });
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending || conflict || !comment.trim() || !state.editable_directions.includes(direction)) return;
    setError(""); setNotice("");
    if (showDiagnosis && query.trim()) {
      setError("Выберите диагноз из списка или очистите поиск");
      return;
    }
    if (!date || date > state.today) {
      setError(`Введите дату в формате ДД.ММ.ГГГГ не позднее ${displayDay(state.today)}`);
      return;
    }
    if (status === "full" && state.start_date && date < state.start_date) {
      setError(`Укажите дату изменения статуса с ${displayDay(state.start_date)} по ${displayDay(state.today)} в формате ДД.ММ.ГГГГ`);
      return;
    }
    const parsed = showDates ? parseInjuryDates(drafts[direction], state.today) : null;
    if (parsed?.error) {
      const field = dateLabels[parsed.field];
      setError({
        invalidDay: `Проверьте поле «${field}». Введите дату в формате ДД.ММ.ГГГГ`,
        futureInjury: "Дата травмы не может быть в будущем",
        beforeInjury: `Проверьте поле «${field}». Дата не может быть раньше травмы`,
      }[parsed.error]);
      return;
    }
    setPending(true);
    const payload = { athlete_id: state.athlete_id, direction, date, status, comment: comment.trim(),
      expected_version: version, ...parsed?.dates, ...(showDiagnosis ? { medical_note: note.trim(), icd10_code: diagnosis?.code } : {}) };
    const signature = JSON.stringify(payload);
    if (retry.current.signature !== signature) retry.current = { signature, id: crypto.randomUUID() };
    try { onSaved(await request<AvailabilitySaved>(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...payload, request_id: retry.current.id }) })); }
    catch (err) { setError(err instanceof Error ? err.message : "Ошибка сохранения"); setConflict(err instanceof RequestError && err.status === 409); }
    finally { setPending(false); }
  }
  async function refreshState() {
    setPending(true);
    try {
      const latest = await request<AvailabilityState>(url);
      onRefreshed(latest); setVersion(latest.version); setConflict(false);
      setError("");
      setNotice("Данные обновлены. Проверьте оба статуса перед повторным сохранением.");
    } catch (err) { setError(err instanceof Error ? err.message : "Ошибка загрузки"); }
    finally { setPending(false); }
  }
  return <form onSubmit={submit} className={styles.form} aria-label={`Изменение доступности: ${directions[direction]}`}>
    <div className={styles.formHeader}>
      <div>
        <h3>{direction === "medical" ? "Медицинский статус" : "Тренерский статус"}</h3>
        <p className={styles.subtitle}>Вы меняете только своё направление. Ограничения {direction === "medical" ? "тренера" : "медштаба"} сохранятся.</p>
      </div>
      <StatusBadge status={status} />
    </div>
    <div className={styles.formBody}>
      {state.editable_directions.length > 1 && <fieldset className={styles.fieldset} disabled={pending || conflict}>
        <legend>Направление</legend>
        <div className={styles.directionOptions}>
          {state.editable_directions.map(value => <label key={value} className={styles.directionOption}>
            <input type="radio" name="availability-direction" value={value} checked={direction === value} onChange={() => onDirectionChange(value)} />
            {directions[value]}
          </label>)}
        </div>
      </fieldset>}
      <fieldset className={styles.fieldset} disabled={pending}>
        <legend>Участие в нагрузке</legend>
        <div className={styles.options}>
          {(Object.keys(labels) as AvailabilityStatus[]).map(value => <label key={value} className={`${styles.option} ${styles.tone}`} data-tone={value} data-selected={status === value}>
            <input type="radio" name={`availability-status-${direction}`} value={value} checked={status === value} onChange={() => updateDraft({ status: value })} />
            <span className={styles.optionTitle}><span className={styles.mark} aria-hidden="true">{marks[value]}</span>{labels[value]}</span>
            <span className={styles.optionHint}>{statusHints[value]}</span>
          </label>)}
        </div>
      </fieldset>
      {status === "full" && otherRestricted && <p role="status" className={styles.notice}>
        Ограничение {otherDirection === "medical" ? "медштаба" : "тренера"} останется: это действие его не снимает.
      </p>}
      <div>
        <h4 className={styles.sectionTitle}><ProtocolIcon name="calendar" />Сроки</h4>
        <div className={styles.dates}>
          <label>
            <span className={styles.label}>{status === "full" ? "Дата изменения статуса" : "Начало ограничения"} <span className={styles.required}>*</span></span>
            <input className={styles.input} inputMode="numeric" placeholder="ДД.ММ.ГГГГ" maxLength={10}
              value={day} onFocus={e => e.target.select()} onChange={e => updateDraft({ day: maskDay(e.target.value) })} required disabled={pending} />
            <ProtocolIcon name="calendar" />
          </label>
          {showDates && injuryFields.map(field => <label key={field}>
            <span className={styles.label}>{field === "expected_return_date" ? "План возврата" : dateLabels[field]}</span>
            <input className={styles.input} inputMode="numeric" placeholder="ДД.ММ.ГГГГ" maxLength={10}
              value={drafts[direction][field]} onFocus={e => e.target.select()}
              onChange={e => updateDraft({ [field]: maskDay(e.target.value) })} disabled={pending} />
            <ProtocolIcon name="calendar" />
          </label>)}
        </div>
        {showDates && <p className={`${styles.hint} ${styles.fieldHint}`}>
          Даты можно уточнить позже. Прогноз не снимает ограничение автоматически.
        </p>}
        {status !== "full" && date && state.start_date && date < state.start_date && <p className={styles.hint}>
          В статистике команды ограничение учитывается с {displayDay(state.start_date)}.
        </p>}
        {date && lastChange && date < lastChange.date && <p className={styles.notice}>
          Запись попадёт в историю. Более позднее решение от {displayDay(lastChange.date)} останется в силе.
        </p>}
      </div>
      {showDiagnosis && <>
        <fieldset className={styles.fieldset} disabled={pending}>
          <legend><span className={styles.sectionTitle}><ProtocolIcon name="medical" />Диагноз по МКБ-10</span></legend>
          {diagnosis && !editingCode ? <button type="button" className={styles.chosenCode}
            aria-label={`Изменить диагноз, ${diagnosis.code}, ${diagnosis.title}`} onClick={() => setEditingCode(true)}>
            <strong>{diagnosis.code}</strong><span>{diagnosis.title}</span><ProtocolIcon name="edit" />
          </button> : <>
            <input type="search" className={styles.input} autoComplete="off" maxLength={100} autoFocus={editingCode}
              aria-label="Поиск по МКБ-10" placeholder="Код, название или ПКС"
              value={query} onChange={event => { setQuery(event.target.value); setLimit(8); setError(""); }} />
            {editingCode && <div className={styles.codeActions}>
              <button type="button" onClick={() => selectDiagnosis(diagnosis)}>Отменить замену</button>
              <button type="button" onClick={() => selectDiagnosis(null)}>Убрать код</button>
            </div>}
            {!query.trim() && !editingCode && previous && <button type="button" className={styles.codeResult}
              onClick={() => selectDiagnosis(previous)}>Использовать текущий код <strong>{previous.code}</strong> · {previous.title}</button>}
            {searching && <div className={styles.codeList} aria-live="polite">
              {codesError ? <button type="button" className={styles.secondary} onClick={() => setCodesError(false)}>
                Не удалось загрузить справочник. Повторить
              </button> : !catalog ? <p className={styles.hint}>Загрузка…</p>
                : !matches.length ? <p className={styles.hint}>Код не найден. Проверьте запрос.</p>
                : <>
                  {matches.slice(0, limit).map(item => <button key={item.code} className={styles.codeResult} type="button"
                    onClick={() => selectDiagnosis(item)}>
                    <strong>{item.code}</strong> · {item.title}
                  </button>)}
                  {matches.length > limit && <button type="button" className={styles.secondary}
                    onClick={() => setLimit(limit + 8)}>Показать ещё</button>}
                </>}
            </div>}
          </>}
        </fieldset>
        <label className={styles.note}>
          <span className={styles.label}>Медицинское пояснение</span>
          <textarea className={styles.input} value={note} onChange={e => updateDraft({ note: e.target.value })}
            placeholder="Например, какая связка повреждена и с какой стороны" maxLength={2000} rows={2} disabled={pending} />
        </label>
      </>}
      <label className={styles.note}>
        <span className={styles.label}>Причина изменения статуса <span className={styles.required}>*</span></span>
        <textarea className={styles.input} value={comment} onChange={e => updateDraft({ comment: e.target.value })}
          placeholder="Что изменилось и какие ограничения нужно учитывать?" required maxLength={1000} rows={2} disabled={pending} />
      </label>
      <p className={styles.audience}><ProtocolIcon name="staff" />Данные видны спортсмену и штабу команды</p>
      {error && <p role="alert" className={styles.error}>{error}</p>}
      {notice && <p role="status" className={styles.notice}>{notice}</p>}
      {conflict && <button type="button" className={styles.secondary} disabled={pending} onClick={() => void refreshState()}>Обновить текущий статус (текст сохранится)</button>}
    </div>
    <div className={styles.actions}>
      <button className={styles.secondary} type="button" disabled={pending} onClick={onCancel}>Отмена</button>
      <button className={styles.primary} disabled={pending || conflict || !comment.trim() || !state.editable_directions.includes(direction)} type="submit">{pending ? "Сохраняем…" : "Сохранить статус"}</button>
    </div>
  </form>;
}
