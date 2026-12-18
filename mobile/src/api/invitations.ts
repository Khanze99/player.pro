import { isCoach } from './teamRoles';
import type { InvitePayload, Me, TeamRole } from './types';

export type InviteRole = 'player' | 'admin' | Exclude<TeamRole, 'athlete'>;

const staffRoles = ['coach', 'fitness_coach', 'medic', 'rehab_specialist', 'masseur'] as const;
export const INVITE_ROLES: readonly InviteRole[] = ['player', 'head_coach', ...staffRoles, 'admin'];

type InvitationSender = Pick<Me, 'global_role' | 'org_id' | 'teams'>;
type InvitationTeam = { id: string; org_id: string };

export function invitationRoles(sender: InvitationSender | undefined): readonly InviteRole[] {
  if (!sender?.org_id) return [];
  if (sender.global_role === 'admin') return INVITE_ROLES;
  if (sender.global_role === 'staff' && sender.teams?.some((team) => isCoach(team.team_role))) {
    return ['player', ...staffRoles];
  }
  return [];
}

export function invitationTeams<T extends InvitationTeam>(
  sender: InvitationSender | undefined,
  teams: readonly T[],
): T[] {
  if (invitationRoles(sender).length === 0) return [];
  const managed = new Set(sender?.teams?.filter((team) => isCoach(team.team_role)).map((team) => team.team_id));
  return teams.filter((team) => team.org_id === sender?.org_id && (
    sender?.global_role === 'admin' || managed.has(team.id)
  ));
}

export function invitationTeamSelection(
  role: InviteRole,
  selected: readonly string[] | null,
  available: readonly string[],
): string[] {
  if (role === 'admin') return [];
  const valid = selected === null ? available.slice(0, 1) : selected.filter((id) => available.includes(id));
  return role === 'player' ? valid.slice(0, 1) : valid;
}

export function invitationPayload(
  role: InviteRole,
  teamIds: string[],
  fields: { identifier: string; name: string },
): InvitePayload {
  return {
    identifier: fields.identifier.trim(),
    name: fields.name.trim() || null,
    global_role: role === 'player' || role === 'admin' ? role : 'staff',
    team_role: role === 'player' ? 'athlete' : role === 'admin' ? null : role,
    team_ids: invitationTeamSelection(role, teamIds, teamIds),
  };
}
