import { redirect } from "next/navigation";

import { api } from "@/lib/api";
import { validReportDay } from "@/lib/reportDay";

export type ReportSearchParams = { day?: string | string[] };

export async function reportSquad(teamId: string, token: string, day: ReportSearchParams["day"], path: string) {
  if (day !== undefined && !validReportDay(day)) redirect(path);
  const squad = await api.squadStatus(teamId, token, day);
  if (day && day >= squad.today) redirect(path);
  return squad;
}
