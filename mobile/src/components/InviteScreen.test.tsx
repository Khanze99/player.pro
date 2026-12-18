import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { Children, isValidElement, type ReactNode, useState } from 'react';

import { useCreateInvite, useMe, useMyTeams } from '@/api/hooks';
import Invite from '@/app/invite';

jest.mock('react', () => ({ ...jest.requireActual<typeof import('react')>('react'), useState: jest.fn() }));
jest.mock('react-native', () => ({
  KeyboardAvoidingView: 'KeyboardAvoidingView', Platform: { OS: 'ios' }, Pressable: 'Pressable',
  ScrollView: 'ScrollView', StyleSheet: { create: (styles: unknown) => styles }, Text: 'Text', View: 'View',
}));
jest.mock('expo-router', () => ({ useRouter: () => ({ back: jest.fn() }) }));
jest.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
jest.mock('@/api/hooks', () => ({ useMe: jest.fn(), useMyTeams: jest.fn(), useCreateInvite: jest.fn() }));
jest.mock('@/api/branding', () => ({ useBranding: () => ({}) }));
jest.mock('@/api/client', () => ({ ApiError: class extends Error {} }));
jest.mock('@/components/Button', () => ({ Button: 'Button' }));
jest.mock('@/components/Field', () => ({ Field: 'Field' }));
jest.mock('@/components/Icons', () => ({ CloseIcon: 'CloseIcon' }));
jest.mock('@/components/OptionChips', () => ({ OptionChips: 'OptionChips' }));
jest.mock('@/components/Screen', () => ({ Screen: 'Screen' }));
jest.mock('@/components/Toast', () => ({ useToast: () => jest.fn() }));
jest.mock('@/components/Typography', () => ({ MicroLabel: 'MicroLabel', ScreenTitle: 'ScreenTitle' }));
jest.mock('@/theme', () => ({ spacing: {}, useStyles: () => ({}), useTheme: () => ({}) }));

type NodeProps = {
  children?: ReactNode;
  accessibilityRole?: string;
  accessibilityLabel?: string;
  accessibilityState?: { checked: boolean };
  title?: string;
  disabled?: boolean;
  options?: string[];
  onPress?: () => void;
  onSelect?: (value: string) => void;
};

let state: unknown[];
let cursor = 0;
const mutate = jest.fn();
const ownTeams = [
  { id: 'a', org_id: 'org', name: 'Team A' },
  { id: 'b', org_id: 'org', name: 'Team B' },
];

function findNodes(node: ReactNode, match: (props: NodeProps) => boolean): NodeProps[] {
  return Children.toArray(node).flatMap((child) => {
    if (!isValidElement<NodeProps>(child)) return [];
    return [...(match(child.props) ? [child.props] : []), ...findNodes(child.props.children, match)];
  });
}

function render() {
  cursor = 0;
  return Invite();
}

function submitButton(tree: ReactNode) {
  return findNodes(tree, (props) => props.title === 'invite.send')[0];
}

beforeEach(() => {
  jest.clearAllMocks();
  state = ['staff@example.com', '', 'medic', null, null];
  jest.mocked(useState).mockImplementation(((initial: unknown) => {
    const index = cursor++;
    if (!(index in state)) state[index] = initial;
    return [state[index], (value: unknown) => { state[index] = value; }];
  }) as typeof useState);
  jest.mocked(useMe).mockReturnValue({
    data: { global_role: 'admin', org_id: 'org' }, isPending: false, isError: false,
  } as ReturnType<typeof useMe>);
  jest.mocked(useMyTeams).mockReturnValue({
    data: [...ownTeams, { id: 'foreign', org_id: 'other', name: 'Foreign Team' }],
    isSuccess: true, isPending: false, isError: false,
  } as ReturnType<typeof useMyTeams>);
  jest.mocked(useCreateInvite).mockReturnValue({ mutate, isPending: false } as unknown as ReturnType<typeof useCreateInvite>);
});

describe('invitation form', () => {
  it.each([
    ['fitness_coach', 'invite.coachAccess'],
    ['rehab_specialist', 'invite.medicalAccess'],
    ['masseur', 'invite.medicalAccess'],
  ])('explains access and sends the selected %s role', (role, hint) => {
    findNodes(render(), (p) => p.options?.includes(role) === true)[0].onSelect!(role);
    const tree = render();
    expect(findNodes(tree, (p) => p.children === hint)).toHaveLength(1);
    submitButton(tree).onPress!();
    expect(mutate.mock.calls[0][0]).toMatchObject({ global_role: 'staff', team_role: role, team_ids: ['a'] });
  });

  it('only offers teams belonging to the administrator organization', () => {
    const checkboxes = findNodes(render(), (p) => p.accessibilityRole === 'checkbox');
    expect(checkboxes.map((p) => p.accessibilityLabel)).toEqual(['Team A', 'Team B']);
    expect(checkboxes.map((p) => p.accessibilityState?.checked)).toEqual([true, false]);
  });

  it('toggles teams and sends a single multi-team invitation', () => {
    findNodes(render(), (p) => p.accessibilityLabel === 'Team B')[0].onPress!();
    submitButton(render()).onPress!();
    expect(mutate).toHaveBeenCalledWith({
      identifier: 'staff@example.com', name: null, global_role: 'staff', team_role: 'medic', team_ids: ['a', 'b'],
    }, expect.any(Object));
  });

  it('does not silently reselect the first team after deselecting everything', () => {
    findNodes(render(), (p) => p.accessibilityLabel === 'Team A')[0].onPress!();
    const button = submitButton(render());
    expect(button.disabled).toBe(true);
    button.onPress!();
    expect(mutate).not.toHaveBeenCalled();
  });

  it('reduces selection when switching to player and removes teams for admin', () => {
    state[3] = ['a', 'b'];
    findNodes(render(), (p) => p.options?.includes('medic') === true)[0].onSelect!('player');
    expect(state[3]).toEqual(['a']);
    submitButton(render()).onPress!();
    expect(mutate.mock.calls[0][0]).toMatchObject({ global_role: 'player', team_ids: ['a'], team_role: 'athlete' });
    findNodes(render(), (p) => p.options?.includes('medic') === true)[0].onSelect!('admin');
    submitButton(render()).onPress!();
    expect(mutate.mock.calls[1][0]).toMatchObject({ global_role: 'admin', team_ids: [], team_role: null });
    expect(mutate.mock.calls[1][0]).not.toHaveProperty('team_id');
  });

  it('blocks staff invitations while teams failed to load', () => {
    jest.mocked(useMyTeams).mockReturnValue({
      data: ownTeams, isSuccess: false, isPending: false, isError: true,
    } as ReturnType<typeof useMyTeams>);
    expect(submitButton(render()).disabled).toBe(true);
  });

  it('does not expose the creation form to staff without coach membership', () => {
    jest.mocked(useMe).mockReturnValue({
      data: { global_role: 'staff', org_id: 'org' }, isPending: false, isError: false,
    } as ReturnType<typeof useMe>);
    expect(submitButton(render())).toBeUndefined();
    expect(useMyTeams).toHaveBeenCalledWith(false);
  });

  it.each(['coach', 'head_coach', 'fitness_coach'] as const)('lets a %s send invitations only to their teams', (role) => {
    jest.mocked(useMe).mockReturnValue({
      data: { global_role: 'staff', org_id: 'org', teams: [
        { team_id: 'a', team_role: role }, { team_id: 'b', team_role: 'medic' },
        { team_id: 'foreign', team_role: 'head_coach' },
      ] }, isPending: false, isError: false,
    } as ReturnType<typeof useMe>);
    state[3] = ['a', 'b', 'foreign'];
    const tree = render();
    expect(useMyTeams).toHaveBeenCalledWith(true);
    expect(findNodes(tree, (p) => p.accessibilityRole === 'checkbox').map((p) => p.accessibilityLabel)).toEqual(['Team A']);
    const options = findNodes(tree, (p) => p.options?.includes('medic') === true)[0];
    expect(options.options).toEqual(['player', 'coach', 'fitness_coach', 'medic', 'rehab_specialist', 'masseur']);
    submitButton(tree).onPress!();
    expect(mutate.mock.calls[0][0]).toMatchObject({ team_ids: ['a'], team_role: 'medic' });
  });

  it('cannot submit a privileged role left in state after losing administrator privileges', () => {
    jest.mocked(useMe).mockReturnValue({
      data: { global_role: 'staff', org_id: 'org', teams: [{ team_id: 'a', team_role: 'head_coach' }] },
      isPending: false, isError: false,
    } as ReturnType<typeof useMe>);
    state[2] = 'admin';
    const button = submitButton(render());
    expect(button.disabled).toBe(true);
    button.onPress!();
    expect(mutate).not.toHaveBeenCalled();
  });
});
