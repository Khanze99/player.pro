"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

type Props = {
  athleteId: string;
  name: string;
  avatarUrl?: string | null;
  profile?: boolean;
  editTeamId?: string;
};

export function AthleteAvatar({ athleteId, name, avatarUrl, profile, editTeamId }: Props) {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState<string>();
  const [preview, setPreview] = useState<string>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const endpoint = `/api/athletes/${athleteId}/avatar`;
  const src = avatarUrl && avatarUrl !== failed ? endpoint + "?" + (avatarUrl.split("?")[1] ?? "") : null;
  const initials = name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();

  function choose(file?: File) {
    setError("");
    setPreview(undefined);
    if (!file) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 5 * 1024 * 1024) {
      setError("Выберите JPEG, PNG или WebP до 5 МБ.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (input.current?.files?.[0] === file) setPreview(String(reader.result));
    };
    reader.onerror = () => setError("Не удалось прочитать файл.");
    reader.readAsDataURL(file);
  }

  async function save() {
    const file = input.current?.files?.[0];
    if (!file || !preview || busy) return;
    setBusy(true);
    setError("");
    try {
      const body = new FormData();
      body.append("file", file);
      const res = await fetch(`${endpoint}?teamId=${editTeamId}`, { method: "PUT", body });
      if (res.status !== 204) {
        setError(
          res.status === 413
            ? "Файл больше 5 МБ."
            : res.status === 400
              ? "Не удалось открыть изображение. Выберите другой файл."
              : [401, 403, 404].includes(res.status)
                ? "Нет доступа. Обновите страницу."
                : "Не удалось сохранить фото. Попробуйте ещё раз.",
        );
        return;
      }
      dialog.current?.close();
      router.refresh();
    } catch {
      setError("Проверьте соединение и попробуйте ещё раз.");
    } finally {
      setBusy(false);
    }
  }

  const size = profile ? 80 : 36;
  const photo = (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center overflow-hidden bg-[var(--accent-soft)] font-semibold text-[var(--accent)] ${profile ? "size-20 rounded-[20px] text-xl" : "size-9 rounded-[9px] text-xs"}`}
    >
      {src ? (
        <Image
          unoptimized
          src={src}
          width={size}
          height={size}
          alt=""
          onError={() => setFailed(avatarUrl ?? undefined)}
        />
      ) : (
        initials || "—"
      )}
    </span>
  );
  if (!editTeamId) return photo;

  const label = `${avatarUrl ? "Заменить" : "Добавить"} фото — ${name}`;
  return (
    <>
      <button
        type="button"
        className="relative shrink-0 cursor-pointer rounded-[20px] hover:ring-2 hover:ring-[var(--accent)]"
        aria-label={label}
        title={label}
        onClick={() => {
          setOpen(true);
          dialog.current?.showModal();
        }}
      >
        {photo}
        <span
          aria-hidden="true"
          className="absolute -bottom-0.5 -right-0.5 grid size-6 place-items-center rounded-full bg-[var(--accent)] text-white ring-2 ring-[var(--surface)]"
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M3 7h4l2-3h6l2 3h4v13H3z" />
            <circle cx="12" cy="13" r="4" />
          </svg>
        </span>
      </button>
      <dialog
        ref={dialog}
        aria-label={label}
        className="m-auto w-96 max-w-[90vw] rounded-xl bg-[var(--surface)] p-6 text-[var(--text)] backdrop:bg-black/50"
        onCancel={(event) => {
          if (busy) event.preventDefault();
        }}
        onClose={() => {
          setOpen(false);
          if (input.current) input.current.value = "";
          choose();
        }}
      >
        <h2 className="text-lg font-semibold">Фото спортсмена</h2>
        <p className="break-words">{name}</p>
        <p className="my-3 text-sm text-[var(--text-muted)]">
          Фото профиля изменится во всех командах. Выберите JPEG, PNG или WebP до 5 МБ.
        </p>
        {open && (preview || src) && (
          <Image
            unoptimized
            width={112}
            height={112}
            className="mx-auto mb-4 size-28 rounded-[28px] object-cover"
            alt="Предпросмотр фото"
            src={preview || src!}
            onError={() => {
              if (preview) {
                setPreview(undefined);
                setError("Выберите другое изображение.");
              }
            }}
          />
        )}
        <input
          ref={input}
          aria-label="Выбрать фото"
          type="file"
          accept="image/jpeg,image/png,image/webp"
          disabled={busy}
          className="w-full text-sm file:mr-2 file:cursor-pointer file:rounded file:bg-[var(--accent-soft)] file:p-2 file:text-[var(--accent)]"
          onChange={(event) => choose(event.target.files?.[0])}
        />
        {error && (
          <p role="alert" className="mt-2 text-sm text-[var(--risk)]">
            {error}
          </p>
        )}
        <div className="mt-5 flex justify-end gap-3 text-sm">
          <button type="button" disabled={busy} onClick={() => dialog.current?.close()}>
            Отмена
          </button>
          <button
            type="button"
            disabled={!preview || busy}
            className="rounded bg-[var(--accent)] px-4 py-2 text-white disabled:opacity-50"
            onClick={save}
          >
            {busy ? "Сохраняем…" : "Сохранить фото"}
          </button>
        </div>
      </dialog>
    </>
  );
}
