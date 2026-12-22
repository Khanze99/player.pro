import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { requireSession } from "@/lib/session";
import Day from "../Day";
import Refresh from "../Refresh";

export default async function Schedule({
  params,
}: {
  params: Promise<{ date: string }>;
}) {
  const { token } = await requireSession();
  const { date } = await params;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) notFound();
  const day = await api.scheduleDay(token, date).catch((e) => {
    if (e instanceof ApiError && [403, 422].includes(e.status)) notFound();
    throw e;
  });
  return (
    <>
      <Refresh />
      <Day key={date} date={date} day={day} />
    </>
  );
}
