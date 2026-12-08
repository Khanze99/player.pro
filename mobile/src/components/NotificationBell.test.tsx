import { describe, expect, it, jest } from '@jest/globals';
import { Children, isValidElement, type ReactNode } from 'react';

import { useUnreadCount } from '@/api/hooks';
import { useIncomingInvitations } from '@/api/incomingInvitations';
import { NotificationBell } from '@/components/NotificationBell';

jest.mock('react', () => ({ ...jest.requireActual<typeof import('react')>('react'), useEffect: jest.fn() }));
jest.mock('react-native', () => ({ AppState: {}, Pressable: 'Pressable', StyleSheet: { create: (styles: unknown) => styles }, Text: 'Text', View: 'View' }));
jest.mock('expo-router', () => ({ useRouter: () => ({ push: jest.fn() }) }));
jest.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string, values?: { count: number }) => `${key}:${values?.count ?? 0}` }) }));
jest.mock('@/api/hooks', () => ({ useUnreadCount: jest.fn() }));
jest.mock('@/api/incomingInvitations', () => ({ useIncomingInvitations: jest.fn() }));
jest.mock('@/components/Icons', () => ({ BellIcon: 'BellIcon' }));
jest.mock('@/theme', () => ({ useStyles: () => ({}), useTheme: () => ({}) }));

function textOf(node: ReactNode): string[] {
  return Children.toArray(node).flatMap((child) => typeof child === 'string'
    ? [child] : isValidElement<{ children?: ReactNode }>(child) ? textOf(child.props.children) : []);
}

describe('notification bell with invitations', () => {
  it('does not count the same invitation both as unread and as pending', () => {
    jest.mocked(useUnreadCount).mockReturnValue({ data: { count: 1 }, refetch: jest.fn() } as unknown as ReturnType<typeof useUnreadCount>);
    jest.mocked(useIncomingInvitations).mockReturnValue({ data: { total: 1 }, refetch: jest.fn() } as unknown as ReturnType<typeof useIncomingInvitations>);
    const tree = NotificationBell();
    expect(tree.props.accessibilityLabel).toBe('notifications.bellUnread:1');
    expect(textOf(tree)).toContain('1');
    expect(textOf(tree)).not.toContain('2');
  });

  it('clears the badge when read, without treating a pending invitation as unread again', () => {
    jest.mocked(useUnreadCount).mockReturnValue({ data: { count: 0 }, refetch: jest.fn() } as unknown as ReturnType<typeof useUnreadCount>);
    jest.mocked(useIncomingInvitations).mockReturnValue({ data: { total: 1 }, refetch: jest.fn() } as unknown as ReturnType<typeof useIncomingInvitations>);
    const tree = NotificationBell();
    expect(tree.props.accessibilityLabel).toBe('notifications.title:0');
    expect(textOf(tree)).not.toContain('1');
  });
});
