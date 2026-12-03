'use client';
import { useQuery, type QueryClient } from '@tanstack/react-query';
import { api, type components } from '@cp-time/api-client';
import { useUser } from '../../components/providers';

export type Sheet = components['schemas']['Timesheet'];
export type QueueItem = components['schemas']['ApprovalQueue'];
export type Review = components['schemas']['SheetReview'];
export type QueueStatus = 'all' | 'PENDING_APPROVAL' | 'APPROVED' | 'RETURNED';
export const approvalKey = ['approvals'] as const;
function required<T>(data: T | undefined): T {
  if (!data) throw new Error('Сервер вернул пустой ответ.');
  return data;
}
export function useQueue({
  month,
  status,
  search,
  assigned,
  page,
  countOnly = false,
}: {
  month: string;
  status: QueueStatus;
  search: string;
  assigned: boolean;
  page: number;
  countOnly?: boolean;
}) {
  const user = useUser();
  return useQuery({
    queryKey: [...approvalKey, user.id, 'queue', month, status, search, assigned, page, countOnly],
    refetchInterval: 60_000,
    queryFn: async ({ signal }) =>
      required(
        (
          await api.GET('/api/v1/timesheets/approval-queue/', {
            signal,
            params: {
              query: {
                month: `${month}-01`,
                assigned_to_me: assigned,
                page,
                page_size: countOnly ? 1 : 20,
                search,
                ...(status !== 'all' ? { status } : {}),
              },
            },
          })
        ).data,
      ),
  });
}
export function useReview(id: number, page: number) {
  const user = useUser();
  return useQuery({
    queryKey: [...approvalKey, user.id, 'review', id, page],
    queryFn: async ({ signal }) =>
      required(
        (
          await api.GET('/api/v1/timesheets/{id}/review/', {
            signal,
            params: { path: { id: String(id) }, query: { page } },
          })
        ).data,
      ),
  });
}
export function useHistory(id: number, page: number) {
  const user = useUser();
  return useQuery({
    queryKey: [...approvalKey, user.id, 'history', id, page],
    queryFn: async ({ signal }) =>
      required(
        (
          await api.GET('/api/v1/timesheets/{id}/history/', {
            signal,
            params: { path: { id: String(id) }, query: { page, page_size: 20 } },
          })
        ).data,
      ),
  });
}
export async function refreshApprovals(client: QueryClient) {
  // Overview, legacy sheet list and employee data may be mounted in the same client.
  await client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== 'session' });
}
