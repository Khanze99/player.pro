import type { TeamRole } from "@/types";

export const COACH_ROLES = new Set<TeamRole>(["head_coach", "coach", "fitness_coach"]);
export const MEDICAL_ROLES = new Set<TeamRole>(["medic", "rehab_specialist", "masseur"]);
