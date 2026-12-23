import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/shared/api/client';
import type { CrStatus } from '@/features/client/changeRequestsApi';
import { qs } from '@/features/projects/projectsApi';

/** Staff side of change requests (/projects/{id}/change-requests): the PM queue. Same statuses as the client portal. */
export type ImpactUnit = 'hours' | 'days' | 'weeks';

export interface Person {
  id: string;
  name: string;
}

export interface StaffCr {
  id: string;
  project_id: string;
  code: string;
  title: string;
  description: string;
  reason: string | null;
  milestone: { id: string; code: string; name: string; due_date: string } | null;
  requested_date: string | null;
  status: CrStatus;
  review_started_at: string | null;
  impact_schedule_value: number | null;
  impact_schedule_unit: ImpactUnit | null;
  impact_effort_value: number | null;
  impact_effort_unit: ImpactUnit | null;
  impact_scope: string | null;
  /** Not sized yet when null. */
  size?: CrSize | null;
  decision_note: string | null;
  decided_by: Person | null;
  decided_at: string | null;
  submitted_by: Person;
  submitted_by_client: boolean;
  /** Approved requests with a milestone only; null otherwise. */
  delivery: CrDelivery | null;
  /** Optimistic-lock counter every change sends back. */
  version: number;
  created_at: string;
  updated_at: string;
}

/** Staff attachments carry the uploader as a person; the client portal flattens it to a name. */
export interface StaffAttachment {
  id: string;
  name: string;
  content_type: string;
  size_bytes: number;
  uploaded_by: Person;
  created_at: string;
}

export type CrSize = 'major' | 'medium' | 'minor';

export type CrDelivery = 'not_started' | 'in_progress' | 'done';

export interface StaffCrList {
  items: StaffCr[];
  total: number;
  counts: Record<string, number>;
}

/** GET /change-requests: every request the signed-in Manager, Account Manager or PM can see, in one call. */
export interface PortfolioCr extends StaffCr {
  project: { id: string; code: string; name: string };
}

export interface PortfolioCrList {
  items: PortfolioCr[];
  /** Requests matching the filters (all pages). */
  total: number;
  page: number;
  page_size: number;
  /** Per status plus `total`, over everything you can see (the filters do not apply). */
  counts: Record<string, number>;
  /** Pending + in review, unfiltered. */
  waiting: number;
}

export interface PortfolioCrQuery {
  status?: CrStatus;
  size?: CrSize;
  q?: string;
  page: number;
  page_size: number;
}

export const useAllChangeRequests = (query: PortfolioCrQuery) =>
  useQuery({
    queryKey: ['staff-cr', 'all', query],
    queryFn: () => api<PortfolioCrList>(`/change-requests${qs({ ...query, q: query.q || undefined })}`),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });

export interface StaffComment {
  id: string;
  body: string;
  internal: boolean;
  author: Person;
  author_is_client: boolean;
  created_at: string;
}

export interface ImpactDraft {
  impact_schedule_value: number | null;
  impact_schedule_unit: ImpactUnit | null;
  impact_effort_value: number | null;
  impact_effort_unit: ImpactUnit | null;
  impact_scope: string | null;
  /** The new milestone date; the milestone only moves when the request is approved. */
  requested_date: string | null;
}

const base = (projectId: string) => `/projects/${projectId}/change-requests`;
const key = (projectId: string | undefined, ...rest: string[]) => ['staff-cr', projectId, ...rest];

export const useStaffChangeRequests = (projectId: string | undefined) =>
  useQuery({
    queryKey: key(projectId),
    enabled: !!projectId,
    queryFn: () => api<StaffCrList>(base(projectId!)),
    // New client submissions show up in the queue without a reload.
    refetchInterval: 30_000,
  });

/** Number of requests waiting for the PM to start a review; feeds the tab badge. */
export function usePendingChangeRequests(projectId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: key(projectId),
    enabled: enabled && !!projectId,
    queryFn: () => api<StaffCrList>(base(projectId!)),
    refetchInterval: 30_000,
    select: (d) => d.counts.pending ?? 0,
  });
}

export const useStaffComments = (projectId: string, requestId: string) =>
  useQuery({
    queryKey: key(projectId, requestId, 'comments'),
    queryFn: () => api<StaffComment[]>(`${base(projectId)}/${requestId}/comments`),
    refetchInterval: 30_000,
  });

export const useStaffAttachments = (projectId: string, requestId: string) =>
  useQuery({
    queryKey: key(projectId, requestId, 'files'),
    queryFn: () => api<StaffAttachment[]>(`${base(projectId)}/${requestId}/attachments`),
  });

/** A 409 means someone else changed the request meanwhile: refresh either way. */
function useAction<T>(projectId: string, run: (v: T) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: run, onSettled: () => qc.invalidateQueries({ queryKey: key(projectId) }) });
}

export const useStartReview = (projectId: string, cr: StaffCr) =>
  useAction<void>(projectId, () =>
    api(`${base(projectId)}/${cr.id}/start-review`, { method: 'POST', body: JSON.stringify({ version: cr.version }) }),
  );

export const useSaveImpact = (projectId: string, cr: StaffCr) =>
  useAction<ImpactDraft>(projectId, (impact) =>
    api(`${base(projectId)}/${cr.id}`, { method: 'PATCH', body: JSON.stringify({ version: cr.version, ...impact }) }),
  );

export const useDecide = (projectId: string, cr: StaffCr) =>
  useAction<{ decision: 'approved' | 'declined'; note?: string }>(projectId, (d) =>
    api(`${base(projectId)}/${cr.id}/decision`, { method: 'POST', body: JSON.stringify({ version: cr.version, ...d }) }),
  );

export function useStaffAddComment(projectId: string, requestId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (c: { body: string; internal: boolean }) =>
      api<StaffComment>(`${base(projectId)}/${requestId}/comments`, { method: 'POST', body: JSON.stringify(c) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key(projectId, requestId, 'comments') }),
  });
}
