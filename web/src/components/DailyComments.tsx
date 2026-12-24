"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";
import { Card } from "@/components/ui/Card";
import { commentAuthor } from "@/lib/teamRoles";
import type { DailyComment } from "@/types";

type Props = { teamId: string; athleteId: string; day: string; comments: DailyComment[] };

export function DailyComments({ teamId, athleteId, day, comments }: Props) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [draft, setDraft] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const mine = comments.find(c => c.mine)?.text ?? "";

  function save(text: string) {
    setFailed(false);
    startTransition(async () => {
      const response = await fetch(`/api/teams/${teamId}/athletes/${athleteId}/comments`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ day, text }),
      }).catch(() => null);
      if (response?.status !== 204) return setFailed(true);
      setDraft(null);
      router.refresh();
    });
  }

  return (
    <Card className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Комментарии штаба · {day.split("-").reverse().join(".")}</h2>
        {draft === null && (
          <button disabled={pending} className="text-[var(--accent)]" onClick={() => setDraft(mine)}>
            {mine ? "Изменить свой" : "+ Добавить"}
          </button>
        )}
      </div>
      {comments.map((c, i) => c.mine && draft !== null ? null : (
        <div key={i} className="border-l-2 border-[var(--accent)] pl-3">
          <div className="text-xs text-[var(--text-muted)]">{commentAuthor(c)}</div>
          <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{c.text}</p>
        </div>
      ))}
      {draft !== null && (
        <div className="space-y-2">
          <textarea className="w-full border border-[var(--border)] bg-transparent p-3" rows={3}
            aria-label="Ваш комментарий" placeholder="На что обратить внимание штабу?"
            disabled={pending} maxLength={500} value={draft} onChange={e => setDraft(e.target.value)} />
          <div className="flex flex-wrap items-center gap-4">
            <span className="text-xs text-[var(--text-muted)]">{draft.length}/500 · Только для штаба</span>
            {mine && <button className="text-[var(--risk)]" disabled={pending}
              onClick={() => window.confirm("Удалить свой комментарий?") && save("")}>Удалить</button>}
            <button disabled={pending} onClick={() => { setDraft(null); setFailed(false); }}>Отмена</button>
            <button className="font-semibold text-[var(--accent)] disabled:opacity-40"
              disabled={pending || !draft.trim() || draft.trim() === mine}
              onClick={() => save(draft.trim())}>Сохранить</button>
          </div>
        </div>
      )}
      {failed && <p role="alert">Не удалось сохранить комментарий. Попробуйте ещё раз.</p>}
    </Card>
  );
}
