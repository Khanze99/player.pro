import { describe, expect, it, jest } from '@jest/globals';
import { Children, isValidElement, type ReactElement, type ReactNode } from 'react';

import type { AppNotification, SquadPlayer } from '@/api/types';
import Notifications from '@/app/notifications';
import { BirthdayBadge } from '@/components/BirthdayBadge';
import { CommentPreview } from '@/components/DailyComments';
import { PlayerRow } from '@/components/CoachHome';
import { SquadRestrictions } from '@/components/SquadRestrictions';
import { defaultTheme } from '@/theme/tokens';

const mockPush = jest.fn();
const mockRead = jest.fn();
const mockNotification: AppNotification = {
  id: 'birthday-1', type: 'athlete_birthday', created_at: '2026-12-14T09:00:00Z',
  read_at: null, team_id: 'team-1', athlete: { id: 'athlete-1', name: 'Демо Игрок' },
  event: null, reasons: [], status: null,
};

jest.mock('react', () => ({
  ...jest.requireActual<typeof import('react')>('react'),
  useState: (initial: unknown) => [initial, jest.fn()],
  useMemo: (factory: () => unknown) => factory(),
  useCallback: (callback: unknown) => callback,
}));
jest.mock('react-native', () => ({
  Pressable: 'Pressable', Text: 'Text', View: 'View', ScrollView: 'ScrollView', ActivityIndicator: 'ActivityIndicator',
  StyleSheet: { create: (styles: unknown) => styles, hairlineWidth: 1 },
}));
jest.mock('expo-image', () => ({ Image: 'Image' }));
jest.mock('expo-router', () => ({ useRouter: () => ({ push: mockPush, back: jest.fn() }) }));
jest.mock('@tanstack/react-query', () => ({ useQueryClient: jest.fn() }));
jest.mock('@/auth/activeTeam', () => ({ activeTeamStore: jest.fn() }));
jest.mock('@/api/hooks', () => ({
  useAvatar: (url?: string) => ({ data: url ? "data:image/webp;base64,photo" : undefined }),
  useMyTeams: jest.fn(), useSquadStatus: jest.fn(),
  useNotifications: () => ({ data: { pages: [{ items: [mockNotification] }] } }),
  useMarkNotificationRead: () => ({ mutate: mockRead }),
  useMarkAllNotificationsRead: () => ({ mutate: jest.fn() }),
}));
jest.mock('@/api/incomingInvitations', () => ({ useIncomingInvitations: () => ({ data: { total: 0 } }) }));
jest.mock('@/components/Icons', () => ({ CakeIcon: 'CakeIcon', BellIcon: 'BellIcon', CloseIcon: 'CloseIcon' }));
jest.mock('@/components/PullToRefresh', () => ({ RefreshableScroll: 'RefreshableScroll' }));
jest.mock('@/components/Screen', () => ({ Screen: 'Screen' }));
jest.mock('@/components/StatTile', () => ({ StatTile: 'StatTile' }));
jest.mock('@/components/NotificationBell', () => ({ NotificationBell: 'NotificationBell' }));
jest.mock('@/components/TeamBadge', () => ({ TeamBadge: 'TeamBadge' }));
jest.mock('@/components/Typography', () => ({ ScreenTitle: 'ScreenTitle', MicroLabel: 'MicroLabel' }));
jest.mock('@/theme', () => {
  const tokens = jest.requireActual<typeof import('@/theme/tokens')>('@/theme/tokens');
  return { ...tokens, useTheme: () => tokens.defaultTheme, useStyles: (factory: (theme: typeof tokens.defaultTheme) => unknown) => factory(tokens.defaultTheme) };
});
jest.mock('react-i18next', () => ({
  useTranslation: () => ({
    i18n: { language: 'ru' },
    t: (key: string, values?: { name?: string }) => {
      const ru = jest.requireActual<{ default: unknown }>('@/i18n/ru').default;
      const result = key.split('.').reduce<unknown>((value, part) => (value as Record<string, unknown>)?.[part], ru);
      return typeof result === 'string' ? result.replace('{{name}}', values?.name ?? '') : key;
    },
  }),
}));

type ElementProps = { children?: ReactNode; numberOfLines?: number; ellipsizeMode?: string; today?: boolean; onPress?: () => void };
function elements(node: ReactNode): ReactElement<ElementProps>[] {
  return Children.toArray(node).flatMap((child) => isValidElement<ElementProps>(child)
    ? [child, ...elements(child.props.children)] : []);
}
function textOf(node: ReactNode): string {
  return Children.toArray(node).map((child) => typeof child === 'string' || typeof child === 'number' ? String(child)
    : isValidElement<ElementProps>(child) ? textOf(child.props.children) : '').join(' ');
}
const player: SquadPlayer = {
  athlete_id: 'athlete-1', name: 'Демо Игрок', position: null,
  readiness: 82, readiness_zone: 'green', acwr: 1.02, load_zone: 'optimal',
  daily_load: 0, load_7d: 100, performance_7d: null, availability: 'full', availability_percent: 100,
  wellness_filled: true, active_injury: false, hr_flag: false, has_pain_points: false, on_period: false,
};

describe('ограничения в составе', () => {
  it.each([
    ['modified', 'ОГРАНИЧЕН', defaultTheme.caution],
    ['unavailable', 'НЕДОСТУПЕН', defaultTheme.risk],
  ] as const)('показывает %s одновременно с другими отметками', (availability, label, tint) => {
    const tree = PlayerRow({
      player: { ...player, availability, wellness_filled: false, has_pain_points: true, is_birthday: true }, last: false,
    });
    expect(textOf(tree)).toContain(label);
    expect(textOf(tree)).toContain('БЕЗ ОПРОСА');
    expect(textOf(tree)).toContain('БОЛЬ');
    expect(JSON.stringify(tree)).toContain(tint);
  });

  it.each(['modified', 'unavailable'] as const)('ставит код на место подписи %s', availability => {
    const tree = PlayerRow({
      player: { ...player, availability, icd10_code: 'S83.5', wellness_filled: false }, last: false,
    });
    expect(textOf(tree)).toContain('S83.5');
    expect(textOf(tree)).not.toMatch(/ОГРАНИЧЕН|НЕДОСТУПЕН/);
    expect(textOf(tree)).toContain('БЕЗ ОПРОСА');
  });

  it('показывает комментарии штаба и привязывает код только к медицинскому ограничению', () => {
    const restricted: SquadPlayer = {
      ...player, availability: 'unavailable', icd10_code: 'S83.5',
      restrictions: [
        { direction: 'medical', status: 'modified', comment: 'Без\nпрыжков' },
        { direction: 'coaching', status: 'unavailable', comment: 'Пропуск матча' },
      ],
    };
    const row = PlayerRow({ player: restricted, last: false });
    expect(elements(row).filter(item => item.type === SquadRestrictions)).toHaveLength(1);
    expect(textOf(row)).not.toContain('S83.5');
    const lines = SquadRestrictions({ player: restricted })!;
    const [medical, coaching] = Children.toArray(lines.props.children);
    expect(textOf(medical)).toMatch(/Медштаб.*S83.5.*Без прыжков/);
    expect(textOf(coaching)).toMatch(/Тренер.*Пропуск матча/);
    expect(textOf(coaching)).not.toContain('S83.5');
    expect(JSON.stringify(medical)).toContain(defaultTheme.caution);
    expect(JSON.stringify(coaching)).toContain(defaultTheme.risk);
    expect(SquadRestrictions({ player: { ...restricted, availability: 'full' } })).toBeNull();
  });

  it('каждому комментарию даёт две строки с многоточием в конце', () => {
    const lines = SquadRestrictions({ player: {
      ...player, availability: 'modified',
      restrictions: [
        { direction: 'medical', status: 'modified', comment: 'Без прыжков. '.repeat(20) },
        { direction: 'coaching', status: 'modified', comment: 'Индивидуальная работа. '.repeat(20) },
      ],
    } });
    const comments = elements(lines).filter(node => node.props.numberOfLines !== undefined);
    expect(comments).toHaveLength(2);
    for (const comment of comments) {
      expect(comment.props).toMatchObject({ numberOfLines: 2, ellipsizeMode: 'tail' });
    }
  });

  it('для старой записи без комментария и кода оставляет источник и статус', () => {
    const lines = SquadRestrictions({ player: {
      ...player, availability: 'modified',
      restrictions: [{ direction: 'medical', status: 'modified', comment: null }],
    } });
    expect(textOf(lines)).toMatch(/Медштаб.*Ограничен/);
  });

  it.each([null, 'full'] as const)('нет отметки при статусе %s даже с травмой', availability => {
    const tree = PlayerRow({ player: { ...player, availability, active_injury: true, icd10_code: 'S83.5' }, last: false });
    expect(textOf(tree)).not.toMatch(/ОГРАНИЧЕН|НЕДОСТУПЕН|S83\.5/);
  });
});

describe('birthday in the squad and bell', () => {
  it('has an accessible label and a fixed 24px non-shrinking chip', () => {
    const badge = BirthdayBadge({});
    expect(badge.props.accessibilityLabel).toBe('Сегодня день рождения');
    expect(badge.props.accessibilityRole).toBe('image');
    expect(badge.props.style).toMatchObject({ width: 24, height: 24, flexShrink: 0 });
    expect(BirthdayBadge({ today: false }).props.accessibilityLabel).toBe('День рождения');
  });

  it.each([undefined, false])('does not show a birthday without an explicit flag (%s)', (flag) => {
    const tree = PlayerRow({ player: { ...player, is_birthday: flag }, last: false });
    expect(elements(tree).filter((node) => node.type === BirthdayBadge)).toHaveLength(0);
    expect(textOf(tree)).not.toContain('день рождения');
  });

  it('keeps the readiness score and birthday alongside a private photo', () => {
    const tree = PlayerRow({
      player: { ...player, avatar_url: '/api/v1/users/athlete-1/avatar?v=1', is_birthday: true },
      last: false,
    });
    expect(JSON.stringify(tree)).toContain('data:image/webp;base64,photo');
    expect(JSON.stringify(tree)).not.toContain('/api/v1/users/');
    expect(textOf(tree)).toContain('82');
    expect(textOf(tree)).toContain('Сегодня день рождения');
    expect(JSON.stringify(PlayerRow({ player, last: false }))).not.toContain('data:image/');
  });

  it('adds a cake and caption without hiding medical flags', () => {
    const tree = PlayerRow({ player: { ...player, is_birthday: true, active_injury: true, has_pain_points: true }, last: false });
    expect(elements(tree).find((node) => node.type === BirthdayBadge)?.props.today).toBe(true);
    expect(textOf(tree)).toContain('Сегодня день рождения');
    expect(textOf(tree)).toContain('ТРАВМА');
    expect(textOf(tree)).toContain('БОЛЬ');
    expect(JSON.stringify(tree)).toContain(defaultTheme.risk);
  });

  it('uses a neutral caption for another squad date', () => {
    const tree = PlayerRow({ player: { ...player, is_birthday: true }, last: true, isToday: false });
    expect(textOf(tree)).toContain('День рождения');
    expect(textOf(tree)).not.toContain('Сегодня');
    expect(elements(tree).find((node) => node.type === BirthdayBadge)?.props.today).toBe(false);
  });

  it('shows neutral birthday notification text and opens the athlete after marking read', () => {
    const tree = Notifications();
    expect(textOf(tree)).toContain('День рождения спортсмена');
    expect(textOf(tree)).toContain('Именинник: Демо Игрок');
    const row = elements(tree).find((node) => node.key?.includes('birthday-1'));
    expect(row).toBeDefined();
    row?.props.onPress?.();
    expect(mockRead).toHaveBeenCalledWith(mockNotification);
    expect(mockPush).toHaveBeenCalledWith({ pathname: '/athlete/[id]', params: { id: 'athlete-1', name: 'Демо Игрок' } });
    expect(elements(tree).find((node) => node.type === BirthdayBadge)?.props.today).toBe(false);
  });
});

it('показывает комментарии штаба на главной, до двух строк на автора', () => {
  const comments = [
    { author: 'Иван Петров', author_role: 'coach' as const, text: 'Проверить технику', mine: true },
    { author: 'Анна Орлова', author_role: 'medic' as const, text: 'После тренировки', mine: false },
  ];
  const row = PlayerRow({ player: { ...player, daily_comments: comments }, last: true });
  const preview = elements(row).find(el => el.type === CommentPreview);
  expect(preview?.props).toMatchObject({ comments });
  const notes = CommentPreview({ comments });
  expect(textOf(notes)).toContain('Иван Петров - Тренер');
  expect(textOf(notes)).toContain('Анна Орлова - Врач');
  expect(elements(notes).filter(el => el.props.numberOfLines === 2)).toHaveLength(2);
  for (const c of comments) {
    expect(textOf(notes)).toContain(c.author);
    expect(textOf(notes)).toContain(c.text);
  }
  expect(CommentPreview({ comments: [] })).toBeNull();
});
