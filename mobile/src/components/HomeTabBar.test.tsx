import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { Children, isValidElement, type ReactNode } from 'react';

import { HomeTabBar } from './HomeTabBar';

jest.mock('react-native', () => ({
  Pressable: 'Pressable',
  Text: 'Text',
  View: 'View',
  StyleSheet: { create: (styles: unknown) => styles, flatten: (style: unknown) => style },
}));
jest.mock('expo-linear-gradient', () => ({ LinearGradient: 'LinearGradient' }));
jest.mock('../theme', () => ({
  spacing: { m: 16 },
  useStyles: () => ({}),
  useTheme: () => ({ gradients: { brand: ['#8E1537', '#6E0F29'] } }),
}));

type Props = Parameters<typeof HomeTabBar>[0];
type ButtonProps = { accessibilityLabel?: string; onPress?: () => void; children?: ReactNode };

const emit = jest.fn<(event: { type: string; target: string; canPreventDefault: boolean }) => { defaultPrevented: boolean }>();
const navigateToTab = jest.fn<(routeKey: string) => void>();

function fixture(): Props {
  return {
    state: {
      index: 0,
      routes: [
        { key: 'home-key', name: 'index' },
        { key: 'calendar-key', name: 'calendar' },
        { key: 'hidden-key', name: 'hidden' },
      ],
    },
    descriptors: {
      'home-key': { options: { title: 'Дом' } },
      'calendar-key': { options: { title: 'Календарь' } },
      'hidden-key': { options: { title: 'Скрытый', tabBarItemStyle: { display: 'none' } } },
    },
    emitter: { emit },
    navigateToTab,
    insets: { top: 0, bottom: 20, left: 0, right: 0 },
  } as unknown as Props;
}

function findButton(node: ReactNode, label: string): ButtonProps | undefined {
  for (const child of Children.toArray(node)) {
    if (!isValidElement<ButtonProps>(child)) continue;
    if (child.props.accessibilityLabel === label) return child.props;
    const found = findButton(child.props.children, label);
    if (found) return found;
  }
}

beforeEach(() => {
  jest.clearAllMocks();
  emit.mockReturnValue({ defaultPrevented: false });
});

describe('HomeTabBar with SDK 58', () => {
  it('emits tabPress and navigates by route key rather than route name', () => {
    const tree = HomeTabBar(fixture());
    const button = findButton(tree, 'Календарь');
    expect(button).toBeDefined();
    button!.onPress!();
    expect(emit).toHaveBeenCalledWith({ type: 'tabPress', target: 'calendar-key', canPreventDefault: true });
    expect(navigateToTab).toHaveBeenCalledWith('calendar-key');
  });

  it('does not navigate when a tabPress listener prevents the action', () => {
    emit.mockReturnValue({ defaultPrevented: true });
    findButton(HomeTabBar(fixture()), 'Календарь')!.onPress!();
    expect(navigateToTab).not.toHaveBeenCalled();
  });

  it('still emits tabPress for the active tab without navigating again', () => {
    findButton(HomeTabBar(fixture()), 'Дом')!.onPress!();
    expect(emit).toHaveBeenCalledWith({ type: 'tabPress', target: 'home-key', canPreventDefault: true });
    expect(navigateToTab).not.toHaveBeenCalled();
  });

  it('does not render tabs hidden by the router', () => {
    expect(findButton(HomeTabBar(fixture()), 'Скрытый')).toBeUndefined();
  });
});
