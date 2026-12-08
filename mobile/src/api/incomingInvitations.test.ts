import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, post } from './client';
import { incomingInvitationKey, useDecideInvitation, useIncomingInvitations } from './incomingInvitations';

jest.mock('@tanstack/react-query', () => ({ useQuery: jest.fn(), useMutation: jest.fn(), useQueryClient: jest.fn() }));
jest.mock('@/auth/session', () => ({ session: (select: (state: { status: string }) => unknown) => select({ status: 'active' }) }));
jest.mock('./client', () => ({ api: jest.fn(), post: jest.fn() }));

const resetQueries = jest.fn<() => Promise<void>>();
const invalidateQueries = jest.fn<(filters?: unknown) => Promise<void>>();

beforeEach(() => {
  jest.clearAllMocks();
  resetQueries.mockResolvedValue(undefined);
  invalidateQueries.mockResolvedValue(undefined);
  jest.mocked(useQueryClient).mockReturnValue({ resetQueries, invalidateQueries } as unknown as ReturnType<typeof useQueryClient>);
});

describe('incoming invitations query', () => {
  it('fetches paginated invitations and refreshes while signed in', async () => {
    useIncomingInvitations(2);
    const options = jest.mocked(useQuery).mock.calls[0][0];
    expect(options).toMatchObject({ queryKey: [...incomingInvitationKey, 2], enabled: true, refetchOnMount: 'always', refetchInterval: 30000 });
    await (options.queryFn as () => Promise<unknown>)();
    expect(api).toHaveBeenCalledWith('/organizations/invites/me?page=2&size=20');
  });
});

describe('invitation decision', () => {
  it('sends one explicit action, without OTP or changing the session', async () => {
    useDecideInvitation();
    const options = jest.mocked(useMutation).mock.calls[0][0]!;
    await (options.mutationFn as (decision: unknown) => Promise<unknown>)({ id: 'invite-1', action: 'accept' });
    expect(post).toHaveBeenCalledWith('/organizations/invites/invite-1/accept', {});
  });

  it('clears and reloads all query scopes after accepting an organization invitation', async () => {
    useDecideInvitation();
    const options = jest.mocked(useMutation).mock.calls[0][0]!;
    await (options.onSuccess as (result: unknown, decision: unknown) => Promise<void>)({}, { id: 'invite-1', action: 'accept' });
    expect(resetQueries).toHaveBeenCalledTimes(1);
    expect(invalidateQueries).not.toHaveBeenCalled();
  });

  it('refreshes the inbox and notification statuses after declining', async () => {
    useDecideInvitation();
    const options = jest.mocked(useMutation).mock.calls[0][0]!;
    await (options.onSuccess as (result: unknown, decision: unknown) => Promise<void>)({}, { id: 'invite-1', action: 'decline' });
    expect(resetQueries).not.toHaveBeenCalled();
    expect(invalidateQueries).toHaveBeenCalledWith({ queryKey: incomingInvitationKey });
    expect(invalidateQueries).toHaveBeenCalledWith({ queryKey: ['notifications'] });
  });
});
