import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { Children, isValidElement, type ReactNode, useState } from 'react';

import { useExerciseFacets, useExerciseSearch } from '@/api/hooks';
import ExercisePicker from '@/app/exercise-picker';

jest.mock('react', () => ({
  ...jest.requireActual<typeof import('react')>('react'), useState: jest.fn(), useEffect: jest.fn(),
}));
jest.mock('react-native', () => ({
  ActivityIndicator: 'ActivityIndicator', FlatList: 'FlatList', Pressable: 'Pressable',
  StyleSheet: { create: (styles: unknown) => styles }, Text: 'Text', View: 'View',
}));
jest.mock('expo-router', () => ({ useRouter: () => ({ back: jest.fn(), push: jest.fn() }) }));
jest.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key, i18n: { language: 'ru' } }) }));
jest.mock('@/api/hooks', () => ({ useExerciseFacets: jest.fn(), useExerciseSearch: jest.fn() }));
jest.mock('@/api/workoutDraft', () => ({ MAX_ITEMS: 30, workoutDraftStore: () => 0 }));
jest.mock('@/components/Button', () => ({ Button: 'Button' }));
jest.mock('@/components/ExerciseThumb', () => ({ ExerciseThumb: 'ExerciseThumb' }));
jest.mock('@/components/Field', () => ({ Field: 'Field' }));
jest.mock('@/components/Icons', () => ({ CheckIcon: 'CheckIcon', CloseIcon: 'CloseIcon' }));
jest.mock('@/components/OptionChips', () => ({ OptionChips: 'OptionChips' }));
jest.mock('@/components/Screen', () => ({ Screen: 'Screen' }));
jest.mock('@/components/Typography', () => ({ MicroLabel: 'MicroLabel', ScreenTitle: 'ScreenTitle' }));
jest.mock('@/theme', () => ({ spacing: {}, useStyles: () => ({}), useTheme: () => ({}) }));

type Props = {
  children?: ReactNode;
  ListHeaderComponent?: ReactNode;
  options?: string[];
  value?: string | null;
  onSelect?: (value: string | null) => void;
};

let state: unknown[];
let cursor = 0;

function findNodes(node: ReactNode, match: (props: Props) => boolean): Props[] {
  return Children.toArray(node).flatMap((child) => {
    if (!isValidElement<Props>(child)) return [];
    return [
      ...(match(child.props) ? [child.props] : []),
      ...findNodes(child.props.children, match),
      ...findNodes(child.props.ListHeaderComponent, match),
    ];
  });
}

function render() {
  cursor = 0;
  return ExercisePicker();
}

function typeFilter() {
  return findNodes(render(), (props) => props.options?.includes('preactivation') === true)[0];
}

beforeEach(() => {
  jest.clearAllMocks();
  state = [];
  jest.mocked(useState).mockImplementation(((initial: unknown) => {
    const index = cursor++;
    if (!(index in state)) state[index] = initial;
    return [state[index], (value: unknown) => { state[index] = value; }];
  }) as typeof useState);
  jest.mocked(useExerciseFacets).mockReturnValue({
    data: {
      body_parts: [{ value: 'upper_legs', count: 10 }], equipment: [{ value: 'band', count: 5 }],
      training_types: [{ value: 'preactivation', count: 8 }, { value: 'general_fitness', count: 16 }],
    },
  } as ReturnType<typeof useExerciseFacets>);
  jest.mocked(useExerciseSearch).mockReturnValue({
    data: { pages: [{ items: [], total: 0 }] }, isSuccess: true, isPending: false, isError: false,
  } as unknown as ReturnType<typeof useExerciseSearch>);
});

describe('exercise training types', () => {
  it('offers pre-activation and general conditioning as a separate filter', () => {
    expect(typeFilter().options).toEqual(['preactivation', 'general_fitness']);
    expect(typeFilter().value).toBeNull();
    expect(jest.mocked(useExerciseSearch).mock.calls.at(-1)?.[0].trainingType).toBeNull();
  });

  it('passes the selected type to search and supports clearing it', () => {
    typeFilter().onSelect!('preactivation');
    expect(typeFilter().value).toBe('preactivation');
    expect(jest.mocked(useExerciseSearch).mock.calls.at(-1)?.[0].trainingType).toBe('preactivation');
    typeFilter().onSelect!(null);
    expect(typeFilter().value).toBeNull();
    expect(jest.mocked(useExerciseSearch).mock.calls.at(-1)?.[0].trainingType).toBeNull();
  });

  it('combines the type with body part and equipment rather than replacing them', () => {
    state = ['', null, 'upper_legs', 'band', false, []];
    typeFilter().onSelect!('general_fitness');
    render();
    expect(jest.mocked(useExerciseSearch).mock.calls.at(-1)?.[0]).toMatchObject({
      trainingType: 'general_fitness', bodyPart: 'upper_legs', equipment: 'band',
    });
  });

  it('still shows types when their collections are empty', () => {
    jest.mocked(useExerciseFacets).mockReturnValue({
      data: { body_parts: [], equipment: [], training_types: [{ value: 'preactivation', count: 0 }, { value: 'general_fitness', count: 0 }] },
    } as unknown as ReturnType<typeof useExerciseFacets>);
    expect(typeFilter().options).toHaveLength(2);
  });

  it('keeps the existing catalog usable with an older backend', () => {
    jest.mocked(useExerciseFacets).mockReturnValue({ data: { body_parts: [], equipment: [] } } as unknown as ReturnType<typeof useExerciseFacets>);
    expect(typeFilter()).toBeUndefined();
    expect(jest.mocked(useExerciseSearch).mock.calls.at(-1)?.[0].trainingType).toBeNull();
  });
});
