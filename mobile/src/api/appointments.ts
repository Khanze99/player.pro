import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useFocusEffect } from 'expo-router';
import { randomUUID } from 'expo-crypto';
import { useCallback, useRef } from 'react';
import { AppState } from 'react-native';
import { api, post } from './client';
import { useMe } from './hooks';
import type { TeamRole } from './types';

export type Role = Exclude<TeamRole, 'athlete'>;
export type Specialist = {
  id: string;
  name: string;
  avatar_url: string | null;
  roles: Role[];
  next_at: string;
};
type Directory = { timezone: string; items: Specialist[]; next_cursor: number | null };
export type Slot = { id: string; starts_at: string; ends_at: string; version: number; location: string };
export type FreeSlot = Slot & { event_conflict: boolean };
export type Visit = Slot & {
  booking_id: string;
  specialist: Omit<Specialist, 'next_at'>;
  can_cancel: boolean;
  cancelled: boolean;
};
type Mine = { timezone: string; items: Visit[]; next_visit: Visit | null };
type Options = { timezone: string; items: FreeSlot[] };
const base = '/appointments';

export function useAppointmentAccess() {
  const { data: me } = useMe();
  const athlete = !!me?.org_id && me.teams.some((team) => team.team_role === 'athlete');
  return {
    key: ['appointments', me?.org_id, me?.id],
    athlete,
  };
}

export function useVisits(from: string, to: string) {
  const access = useAppointmentAccess();
  const client = useQueryClient();
  useFocusEffect(
    useCallback(() => {
      if (!access.athlete) return;
      function refresh() {
        void client.invalidateQueries({ queryKey: ['appointments'] });
      }
      refresh();
      const listener = AppState.addEventListener('change', (state) => {
        if (state === 'active') refresh();
      });
      return () => listener.remove();
    }, [access.athlete, client]),
  );
  return useQuery({
    queryKey: [...access.key, 'mine', from, to],
    enabled: access.athlete,
    queryFn: () => api<Mine>(`${base}/mine?from=${from}&to=${to}`),
  });
}

export function useSpecialists(day: string, role: Role | '', active: boolean) {
  const access = useAppointmentAccess();
  return useInfiniteQuery({
    queryKey: [...access.key, 'list', day, role],
    enabled: access.athlete && active,
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api<Directory>(`${base}/specialists?date=${day}&cursor=${pageParam}${role ? '&role=' + role : ''}`),
    getNextPageParam: (page) => page.next_cursor,
  });
}

export function useOptions(id: string | undefined, day: string, role: Role | '') {
  const access = useAppointmentAccess();
  return useQuery({
    queryKey: [...access.key, 'options', id, day, role],
    enabled: access.athlete && !!id,
    queryFn: () =>
      api<Options>(`${base}/specialists/${id}/slots?from=${day}&to=${day}${role ? '&role=' + role : ''}`),
  });
}

type Intent = { kind: 'book'; slot: FreeSlot } | { kind: 'cancel'; visit: Visit };
export function useAppointmentAction() {
  const client = useQueryClient();
  const previous = useRef({ key: '', id: '' });
  return useMutation({
    mutationFn: async (action: Intent) => {
      const key =
        action.kind === 'book'
          ? `book/${action.slot.id}/${action.slot.version}`
          : `cancel/${action.visit.booking_id}`;
      if (previous.current.key !== key) previous.current = { key, id: randomUUID() };
      const request_id = previous.current.id;
      if (action.kind === 'book')
        return post<Visit>(`${base}/slots/${action.slot.id}/book`, {
          request_id,
          expected_version: action.slot.version,
        });
      await post(`${base}/bookings/${action.visit.booking_id}/cancel`, { request_id });
      return null;
    },
    onSettled: () => {
      for (const root of ['appointments', 'notifications'])
        void client.invalidateQueries({ queryKey: [root] });
    },
  });
}
