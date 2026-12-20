import { isCoach } from './teamRoles';
import type { Features, MacroTotals, MealType, Me } from './types';

export type DiarySection = 'wellness' | 'workouts' | 'meals';

export function diarySections(
  me: Pick<Me, 'global_role' | 'org_id' | 'teams'> | undefined,
  team: { id: string; org_id: string } | undefined,
  features?: Features,
): DiarySection[] {
  if (!me?.org_id || !team || team.org_id !== me.org_id || me.global_role === 'player') return [];
  const role = me.teams.find((membership) => membership.team_id === team.id)?.team_role;
  // История состояния доступна штабу и администратору организации.
  // Дневник тренировок и питания требует роли тренера именно в этой команде.
  if (me.global_role !== 'admin' && (!role || role === 'athlete')) return [];
  const sections: DiarySection[] = ['wellness'];
  if (!isCoach(role)) return sections;
  if (features?.workouts) sections.push('workouts');
  if (features?.nutrition) sections.push('meals');
  return sections;
}

export interface CompletedSet {
  position: number;
  set_index: number;
  exercise_id: string;
  has_image: boolean;
  name_ru: string;
  name_en: string;
  name_es: string;
  reps: number | null;
  weight_kg: number | null;
  duration_sec: number | null;
}

export interface AthleteDiary {
  workouts: {
    day: string;
    event_id: string;
    name: string | null;
    minutes: number;
    exertion: number | null;
    sets: CompletedSet[];
  }[];
  meals: (MacroTotals & { day: string; meal: MealType; name: string; grams: number })[];
}

export function groupBy<T, K>(rows: T[], key: (row: T) => K): [K, T[]][] {
  const groups = new Map<K, T[]>();
  for (const row of rows) {
    const id = key(row);
    const group = groups.get(id);
    if (group) group.push(row);
    else groups.set(id, [row]);
  }
  return Array.from(groups);
}

export function sumMacros(entries: MacroTotals[]): MacroTotals {
  const total = (key: keyof MacroTotals) =>
    Math.round(entries.reduce((sum, entry) => sum + entry[key], 0) * 10) / 10;
  return { kcal: total('kcal'), protein: total('protein'), fat: total('fat'), carbs: total('carbs') };
}
