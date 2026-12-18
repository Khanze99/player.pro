import { describe, expect, it } from '@jest/globals';

import { invitationPayload, invitationRoles, invitationTeams, invitationTeamSelection } from './invitations';
import type { Me } from './types';

const teams = ['team-a', 'team-b', 'team-c'];

const head: Pick<Me, 'global_role' | 'org_id' | 'teams'> = {
  global_role: 'staff', org_id: 'org', teams: [
    { team_id: 'team-a', team_name: 'A', team_role: 'head_coach' },
    { team_id: 'team-b', team_name: 'B', team_role: 'coach' },
    { team_id: 'foreign', team_name: 'Foreign', team_role: 'head_coach' },
  ],
};

describe('invitation permissions', () => {
  it.each(['coach', 'head_coach', 'fitness_coach'] as const)('lets a %s invite without granting elevated roles', (role) => {
    expect(invitationRoles({ ...head, teams: [{ ...head.teams[0], team_role: role }] })).toEqual(['player', 'coach', 'fitness_coach', 'medic', 'rehab_specialist', 'masseur']);
    expect(invitationRoles({ ...head, global_role: 'admin' })).toContain('admin');
    expect(invitationRoles({ ...head, org_id: null })).toEqual([]);
    expect(invitationRoles(undefined)).toEqual([]);
  });

  it.each(['medic', 'rehab_specialist', 'masseur', 'athlete'] as const)('does not allow a %s to invite', (role) => {
    expect(invitationRoles({ ...head, teams: [{ ...head.teams[0], team_role: role }] })).toEqual([]);
  });

  it('only offers teams where the sender is a coach in the same organization', () => {
    const available = [
      { id: 'team-a', org_id: 'org' }, { id: 'team-b', org_id: 'org' },
      { id: 'team-c', org_id: 'org' }, { id: 'foreign', org_id: 'other' },
    ];
    expect(invitationTeams(head, available)).toEqual(available.slice(0, 2));
    expect(invitationTeams({ ...head, global_role: 'admin' }, available)).toEqual(available.slice(0, 3));
  });
});

describe('invitation team selection', () => {
  it('initially selects one team but preserves an explicitly empty selection', () => {
    expect(invitationTeamSelection('medic', null, teams)).toEqual(['team-a']);
    expect(invitationTeamSelection('medic', [], teams)).toEqual([]);
  });

  it('allows staff several teams, players only one and admins none', () => {
    expect(invitationTeamSelection('coach', teams, teams)).toEqual(teams);
    expect(invitationTeamSelection('player', teams, teams)).toEqual(['team-a']);
    expect(invitationTeamSelection('admin', teams, teams)).toEqual([]);
  });

  it('drops removed or foreign teams rather than falling back to an arbitrary team', () => {
    expect(invitationTeamSelection('medic', ['foreign', 'team-b'], teams)).toEqual(['team-b']);
    expect(invitationTeamSelection('coach', ['foreign'], teams)).toEqual([]);
  });
});

describe('invitation payload', () => {
  it.each(['coach', 'head_coach', 'fitness_coach', 'medic', 'rehab_specialist', 'masseur'] as const)('sends one shared %s role for all selected teams', (role) => {
    expect(invitationPayload(role, teams, { identifier: ' staff@example.com ', name: ' Test Staff ' })).toEqual({
      identifier: 'staff@example.com', name: 'Test Staff', global_role: 'staff', team_role: role, team_ids: teams,
    });
  });

  it('uses the same team_ids contract for a player', () => {
    expect(invitationPayload('player', ['team-b'], { identifier: 'player@example.com', name: '' })).toEqual({
      identifier: 'player@example.com', name: null, global_role: 'player', team_role: 'athlete', team_ids: ['team-b'],
    });
  });

  it('does not send stale team selections for an organization admin', () => {
    expect(invitationPayload('admin', teams, { identifier: 'admin@example.com', name: '' })).toEqual({
      identifier: 'admin@example.com', name: null, global_role: 'admin', team_role: null, team_ids: [],
    });
  });
});
