import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { Children, isValidElement, type ReactNode, useState } from 'react';

import { useDecideInvitation, useIncomingInvitations } from '@/api/incomingInvitations';
import Invitations from '@/app/invitations';
import { confirmAction } from '@/components/confirm';

jest.mock('react', () => ({ ...jest.requireActual<typeof import('react')>('react'), useState: jest.fn(), useCallback: (fn: unknown) => fn }));
jest.mock('react-native', () => ({ ActivityIndicator: 'ActivityIndicator', Pressable: 'Pressable', StyleSheet: { create: (styles: unknown) => styles }, Text: 'Text', View: 'View' }));
jest.mock('expo-router', () => ({ useRouter: () => ({ back: jest.fn() }), useFocusEffect: jest.fn() }));
jest.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key, i18n: { language: 'ru' } }) }));
jest.mock('@/api/incomingInvitations', () => ({ useIncomingInvitations: jest.fn(), useDecideInvitation: jest.fn() }));
jest.mock('@/api/client', () => ({ ApiError: class extends Error {} }));
jest.mock('@/components/confirm', () => ({ confirmAction: jest.fn() }));
jest.mock('@/components/Button', () => ({ Button: 'Button' }));
jest.mock('@/components/OutlineButton', () => ({ OutlineButton: 'OutlineButton' }));
jest.mock('@/components/Icons', () => ({ CloseIcon: 'CloseIcon' }));
jest.mock('@/components/PullToRefresh', () => ({ RefreshableScroll: 'RefreshableScroll' }));
jest.mock('@/components/Screen', () => ({ Screen: 'Screen' }));
jest.mock('@/components/Toast', () => ({ useToast: () => jest.fn() }));
jest.mock('@/components/Typography', () => ({ MicroLabel: 'MicroLabel', ScreenTitle: 'ScreenTitle' }));
jest.mock('@/theme', () => ({ spacing: {}, useStyles: () => ({}), useTheme: () => ({}) }));

type Props = { children?: ReactNode; title?: string; disabled?: boolean; onPress?: () => void };
function find(node: ReactNode, match: (props: Props) => boolean): Props[] {
  return Children.toArray(node).flatMap((child) => !isValidElement<Props>(child) ? [] : [
    ...(match(child.props) ? [child.props] : []), ...find(child.props.children, match),
  ]);
}
const mutate = jest.fn();
const item = { id: 'invite-1', organization: { id: 'org', name: 'Demo club' }, invited_by: { id: 'coach', name: 'Demo coach' }, global_role: 'player', team_role: 'athlete', teams: [{ id: 'a', name: 'Team A' }], expires_at: '2026-12-20T12:00:00Z', can_accept: true };

beforeEach(() => {
  jest.clearAllMocks();
  let cursor = 0;
  jest.mocked(useState).mockImplementation(((initial: unknown) => [cursor++ === 0 ? 1 : initial, jest.fn()]) as unknown as typeof useState);
  jest.mocked(useIncomingInvitations).mockReturnValue({ data: { items: [item], total: 1, page: 1, size: 20 }, isSuccess: true, isPending: false, isError: false, refetch: jest.fn() } as unknown as ReturnType<typeof useIncomingInvitations>);
  jest.mocked(useDecideInvitation).mockReturnValue({ mutate, isPending: false } as unknown as ReturnType<typeof useDecideInvitation>);
});

describe('incoming invitations screen', () => {
  it('requires confirmation of data sharing before accepting', () => {
    const tree = Invitations();
    find(tree, (props) => props.title === 'incomingInvites.accept')[0].onPress!();
    expect(mutate).not.toHaveBeenCalled();
    expect(confirmAction).toHaveBeenCalledWith(expect.objectContaining({ message: 'incomingInvites.confirmPlayer' }));
    jest.mocked(confirmAction).mock.calls[0][0].onConfirm();
    expect(mutate).toHaveBeenCalledWith({ id: 'invite-1', action: 'accept' }, expect.any(Object));
  });

  it('declines without an OTP round trip', () => {
    find(Invitations(), (props) => props.title === 'incomingInvites.decline')[0].onPress!();
    expect(mutate).toHaveBeenCalledWith({ id: 'invite-1', action: 'decline' }, expect.any(Object));
  });

  it('blocks acceptance of an invitation with changed permissions but allows declining it', () => {
    jest.mocked(useIncomingInvitations).mockReturnValue({ data: { items: [{ ...item, can_accept: false }], total: 1 }, isSuccess: true, refetch: jest.fn() } as unknown as ReturnType<typeof useIncomingInvitations>);
    const tree = Invitations();
    const accept = find(tree, (props) => props.title === 'incomingInvites.accept')[0];
    expect(accept.disabled).toBe(true);
    accept.onPress!();
    expect(confirmAction).not.toHaveBeenCalled();
    expect(find(tree, (props) => props.title === 'incomingInvites.decline')[0].disabled).toBe(false);
  });

  it('blocks repeated decisions while a request is pending', () => {
    jest.mocked(useDecideInvitation).mockReturnValue({ mutate, isPending: true, variables: { id: item.id, action: 'accept' } } as unknown as ReturnType<typeof useDecideInvitation>);
    const tree = Invitations();
    for (const title of ['incomingInvites.accept', 'incomingInvites.decline']) {
      const button = find(tree, (props) => props.title === title)[0];
      expect(button.disabled).toBe(true);
      button.onPress!();
    }
    expect(mutate).not.toHaveBeenCalled();
  });

  it('offers retry instead of displaying stale invitation actions after a load error', () => {
    jest.mocked(useIncomingInvitations).mockReturnValue({ data: { items: [item] }, isError: true, refetch: jest.fn() } as unknown as ReturnType<typeof useIncomingInvitations>);
    const tree = Invitations();
    expect(find(tree, (props) => props.title === 'incomingInvites.accept')).toEqual([]);
    expect(find(tree, (props) => props.title === 'common.retry')).toHaveLength(1);
  });
});
