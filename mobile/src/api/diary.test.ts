import { expect, test } from '@jest/globals';

import { diarySections, groupBy, sumMacros } from './diary';
import type { TeamMembership } from './types';

const teams: TeamMembership[] = [
  { team_id: 'a', team_name: 'A', team_role: 'coach' },
  { team_id: 'b', team_name: 'B', team_role: 'medic' },
  { team_id: 'c', team_name: 'C', team_role: 'head_coach' },
  { team_id: 'e', team_name: 'E', team_role: 'fitness_coach' },
  { team_id: 'f', team_name: 'F', team_role: 'rehab_specialist' },
  { team_id: 'g', team_name: 'G', team_role: 'masseur' },
  { team_id: 'd', team_name: 'D', team_role: 'athlete' },
];
const flags = { cycle: false, nutrition: true, workouts: true };

const staff = { global_role: 'staff' as const, org_id: 'club', teams };
const admin = { ...staff, global_role: 'admin' as const };
const team = (id: string) => ({ id, org_id: 'club' });

test('у тренера полный дневник только в тех командах, где он тренер', () => {
  for (const id of ['a', 'c', 'e']) {
    expect(diarySections(staff, team(id), flags)).toEqual(['wellness', 'workouts', 'meals']);
  }
  for (const id of ['b', 'f', 'g']) {
    expect(diarySections(staff, team(id), flags)).toEqual(['wellness']);
  }
  for (const id of ['d', 'other']) expect(diarySections(staff, team(id), flags)).toEqual([]);
});

test('администратор видит состояние во всех своих командах, в том числе без назначения', () => {
  expect(diarySections(admin, team('empty'), flags)).toEqual(['wellness']);
  expect(diarySections(admin, team('b'), flags)).toEqual(['wellness']);
  expect(diarySections(admin, team('a'), flags)).toEqual(['wellness', 'workouts', 'meals']);
  expect(diarySections(admin, team('empty'))).toEqual(['wellness']);
});

test('нет доступа к чужой организации, без команды или в режиме игрока', () => {
  expect(diarySections(admin, { id: 'a', org_id: 'other' }, flags)).toEqual([]);
  expect(diarySections(admin, undefined, flags)).toEqual([]);
  expect(diarySections(undefined, team('a'), flags)).toEqual([]);
  expect(diarySections({ ...staff, global_role: 'player' }, team('a'), flags)).toEqual([]);
  expect(diarySections({ ...admin, org_id: null }, team('a'), flags)).toEqual([]);
});

test('выключенные разделы скрыты', () => {
  expect(diarySections(staff, team('a'), { ...flags, workouts: false })).toEqual(['wellness', 'meals']);
  expect(diarySections(staff, team('a'), { ...flags, nutrition: false })).toEqual(['wellness', 'workouts']);
  expect(diarySections(staff, team('a'))).toEqual(['wellness']);
});

test('два блока одного упражнения сохраняют порядок и свои подходы', () => {
  const sets = [
    { position: 0, reps: 6 },
    { position: 0, reps: 5 },
    { position: 2, reps: 8 },
  ];
  expect(groupBy(sets, (s) => s.position)).toEqual([
    [0, sets.slice(0, 2)],
    [2, sets.slice(2)],
  ]);
});

test('КБЖУ суммируются по фактическим порциям без округления отдельных продуктов', () => {
  expect(
    sumMacros([
      { kcal: 111.4, protein: 6.2, fat: 4.1, carbs: 10 },
      { kcal: 80.4, protein: 2.4, fat: 0.1, carbs: 14.8 },
    ]),
  ).toEqual({ kcal: 191.8, protein: 8.6, fat: 4.2, carbs: 24.8 });
});
