import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { session } from '@/auth/session';

import { api, post } from './client';
import type { GlobalRole, Invitation, TeamRole } from './types';

export interface IncomingInvitation {
  id: string;
  organization: { id: string; name: string };
  invited_by: { id: string; name: string };
  global_role: GlobalRole;
  team_role: TeamRole | null;
  teams: { id: string; name: string }[];
  expires_at: string;
  can_accept: boolean;
}

export interface IncomingInvitationPage {
  items: IncomingInvitation[];
  total: number;
  page: number;
  size: number;
}

export const incomingInvitationKey = ['incoming-invitations'] as const;
export type InvitationDecision = { id: string; action: 'accept' | 'decline' };

export function useIncomingInvitations(page = 1) {
  const active = session((state) => state.status === 'active');
  return useQuery({
    queryKey: [...incomingInvitationKey, page],
    enabled: active,
    queryFn: () => api<IncomingInvitationPage>(`/organizations/invites/me?page=${page}&size=20`),
    refetchOnMount: 'always',
    refetchInterval: 30_000,
  });
}

export function useDecideInvitation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: InvitationDecision) =>
      post<Invitation>(`/organizations/invites/${encodeURIComponent(id)}/${action}`, {}),
    onSuccess: async (_result, { action }) => {
      if (action === 'accept') {
        // Меняются организация, роли и область видимости: не оставляем старые
        // данные/брендирование в активных экранах, сессия при этом сохраняется.
        await qc.resetQueries();
      } else {
        await Promise.all([
          qc.invalidateQueries({ queryKey: incomingInvitationKey }),
          qc.invalidateQueries({ queryKey: ['notifications'] }),
        ]);
      }
    },
    onError: () => {
      void qc.invalidateQueries({ queryKey: incomingInvitationKey });
      void qc.invalidateQueries({ queryKey: ['notifications'] });
    },
  });
}
