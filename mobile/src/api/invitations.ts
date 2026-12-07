import type { GlobalRole, InvitePayload, Me, TeamRole } from './types';

export type InviteRole = 'player' | 'head_coach' | 'coach' | 'medic' | 'admin';

export const INVITE_ROLES: readonly InviteRole[] = ['player', 'head_coach', 'coach', 'medic', 'admin'];

type InvitationSender = Pick<Me, 'global_role' | 'org_id' | 'teams'>;
type InvitationTeam = { id: string; org_id: string };

const isCoach = (role: TeamRole) => role === 'coach' || role === 'head_coach';

export function invitationRoles(sender: InvitationSender | undefined): readonly InviteRole[] {
  if (!sender?.org_id) return [];
  if (sender.global_role === 'admin') return INVITE_ROLES;
  if (sender.global_role === 'staff' && sender.teams?.some((team) => isCoach(team.team_role))) {
    return ['player', 'coach', 'medic'];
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

const ROLE_MAP: Record<InviteRole, { global_role: GlobalRole; team_role: TeamRole | null }> = {
  player: { global_role: 'player', team_role: 'athlete' },
  head_coach: { global_role: 'staff', team_role: 'head_coach' },
  coach: { global_role: 'staff', team_role: 'coach' },
  medic: { global_role: 'staff', team_role: 'medic' },
  admin: { global_role: 'admin', team_role: null },
};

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
  const base = {
    identifier: fields.identifier.trim(),
    name: fields.name.trim() || null,
    ...ROLE_MAP[role],
  };
  return { ...base, team_ids: invitationTeamSelection(role, teamIds, teamIds) };
}
