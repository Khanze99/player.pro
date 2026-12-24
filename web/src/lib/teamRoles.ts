import type { DailyComment, TeamRole } from "@/types";

export const COACH_ROLES = new Set<TeamRole>(["head_coach", "coach", "fitness_coach"]);
export const MEDICAL_ROLES = new Set<TeamRole>(["medic", "rehab_specialist", "masseur"]);

const roleNames: Record<TeamRole, string> = {
  head_coach: "Главный тренер",
  coach: "Тренер",
  fitness_coach: "Тренер ОФП",
  medic: "Врач",
  rehab_specialist: "Реабилитолог",
  masseur: "Массажист",
  athlete: "Игрок",
};

export function commentAuthor({ author, author_role, mine }: DailyComment) {
  const role = author_role && roleNames[author_role];
  if (author && role) return `${author} - ${role}`;
  return author || role || (mine ? "Вы" : "Штаб");
}
