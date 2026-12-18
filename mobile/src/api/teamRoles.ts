import type { TeamRole } from './types';

export function isCoach(role: TeamRole | undefined): boolean {
  return role === 'head_coach' || role === 'coach' || role === 'fitness_coach';
}
