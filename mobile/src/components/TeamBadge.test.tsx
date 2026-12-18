import { expect, jest, test } from '@jest/globals';
import { Children, isValidElement, type ReactNode } from 'react';

import { TeamBadge } from './TeamBadge';

jest.mock('react', () => ({
  ...jest.requireActual<typeof import('react')>('react'),
  useState: (initial: boolean) => [initial, jest.fn()],
}));
jest.mock('react-native', () => ({
  View: 'View', Text: 'Text', StyleSheet: { create: (styles: unknown) => styles },
}));
jest.mock('expo-image', () => ({ Image: 'Image' }));
jest.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
jest.mock('@/api/branding', () => ({ useBranding: () => ({}), logoUri: () => '/logo.png' }));
jest.mock('@/auth/activeTeam', () => ({ activeTeamStore: () => 'active' }));
jest.mock('@/api/hooks', () => ({
  useMyTeams: () => ({
    data: [
      { id: 'other', name: 'Другая команда' },
      { id: 'active', name: 'Команда Север', short_name: 'Север' },
    ],
  }),
}));
jest.mock('@/theme', () => {
  const tokens = jest.requireActual<typeof import('@/theme/tokens')>('@/theme/tokens');
  return {
    ...tokens,
    useTheme: () => tokens.defaultTheme,
    useStyles: (factory: (theme: typeof tokens.defaultTheme) => unknown) => factory(tokens.defaultTheme),
  };
});

test.each([true, false])('показывает полное имя активной команды без обрезки, inline=%s', (inline) => {
  const badge = TeamBadge({ inline })!;
  const label = Children.toArray(badge.props.children).find(
    (node) => isValidElement<{ children: ReactNode }>(node) && node.props.children === 'КОМАНДА СЕВЕР',
  );
  expect(label).toBeDefined();
  expect(label).not.toHaveProperty('props.numberOfLines');
  if (inline) {
    for (const style of badge.props.style.filter(Boolean)) expect(style).not.toHaveProperty('maxWidth');
  }
});
