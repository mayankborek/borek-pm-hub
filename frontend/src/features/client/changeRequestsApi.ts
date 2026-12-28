import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, applyAuth } from '@/shared/api/client';
import { env } from '@/shared/config/env';

/** What the client portal API returns for a change request: no effort hours, no internal people. */
export type CrStatus = 'pending' | 'in_review' | 'waiting_for_client' | 'approved' | 'declined';
/** Not decided yet. */
export const isOpenCr = (status: CrStatus) => status === 'pending' || status === 'in_review' || status === 'waiting_for_client';

export interface CrItem {
  id: string;
  code: string;
  title: string;
  status: CrStatus;
  description: string;
  reason: string | null;
  milestone: { code: string; name: string } | null;
  /** The date asked for; once the assessment is sent, the new date it proposes. */
  requested_date: string | null;
  /** The date asked for before the assessment, if it was recorded. */
  client_requested_date: string | null;
  /** The milestone's date when the assessment was sent. */
  assessed_due_date: string | null;
  review_started_at: string | null;
  /** When the assessment was sent for approval; the impact fields are null until then. */
  sent_to_client_at: string | null;
  impact_schedule_value: number | null;
  impact_schedule_unit: 'hours' | 'days' | 'weeks' | null;
  impact_scope: string | null;
  decision_note: string | null;
  decided_at: string | null;
  submitted_by: string;
  submitted_at: string;
  /** Sent with the decision: it names what was reviewed. */
  version: number;
}

export interface CrList {
  items: CrItem[];
  counts: Record<string, number>;
}

export interface CrComment {
  id: string;
  body: string;
  author: string;
  from_client: boolean;
  created_at: string;
}

export interface CrAttachment {
  id: string;
  name: string;
  content_type: string;
  size_bytes: number;
  uploaded_by: string;
  created_at: string;
}

export interface CrMilestone {
  id: string;
  code: string;
  name: string;
  due_date: string;
}

export interface CrDraft {
  title: string;
  description: string;
  reason?: string;
  milestone_id?: string;
  requested_date?: string;
}

interface Roadmap {
  phases: { milestones: CrMilestone[] }[];
  unphased_milestones: CrMilestone[];
}

const base = (projectId: string) => `/client/projects/${projectId}`;
const key = (projectId: string | undefined, ...rest: string[]) => ['client-cr', projectId, ...rest];

/**
 * The portal now runs on the API, so the project's id is already the real one. The state flags stay
 * so the pages that read them keep working.
 */
export function useApiProjectId(project: { id: string }) {
  return { id: project.id as string | undefined, isPending: false, isError: false, missing: false };
}

export const useChangeRequests = (projectId: string | undefined) =>
  useQuery({
    queryKey: key(projectId),
    enabled: !!projectId,
    queryFn: () => api<CrList>(`${base(projectId!)}/change-requests`),
    // Tracking: pick up the team's decisions and replies without a reload.
    refetchInterval: 60_000,
  });

export const useShareableMilestones = (projectId: string | undefined) =>
  useQuery({
    queryKey: key(projectId, 'milestones'),
    enabled: !!projectId,
    queryFn: async () => {
      const r = await api<Roadmap>(`${base(projectId!)}/roadmap`);
      return [...r.phases.flatMap((p) => p.milestones), ...r.unphased_milestones].sort((a, b) =>
        a.due_date.localeCompare(b.due_date),
      );
    },
  });

export function useComments(projectId: string | undefined, requestId: string | undefined) {
  return useQuery({
    queryKey: key(projectId, requestId ?? '', 'comments'),
    enabled: !!projectId && !!requestId,
    queryFn: () => api<CrComment[]>(`${base(projectId!)}/change-requests/${requestId}/comments`),
    refetchInterval: 30_000,
  });
}

export function useAttachments(projectId: string | undefined, requestId: string | undefined) {
  return useQuery({
    queryKey: key(projectId, requestId ?? '', 'files'),
    enabled: !!projectId && !!requestId,
    queryFn: () => api<CrAttachment[]>(`${base(projectId!)}/change-requests/${requestId}/attachments`),
  });
}

/** Raises a request, then uploads any files to it. A failed upload does not undo the request. */
export function useSubmitChangeRequest(projectId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ draft, files }: { draft: CrDraft; files: File[] }) => {
      const created = await api<CrItem>(`${base(projectId!)}/change-requests`, {
        method: 'POST',
        body: JSON.stringify(draft),
      });
      const failed: string[] = [];
      for (const file of files) {
        const form = new FormData();
        form.append('file', file);
        try {
          await api(`${base(projectId!)}/change-requests/${created.id}/attachments`, { method: 'POST', body: form });
        } catch {
          failed.push(file.name);
        }
      }
      return { created, failed };
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: key(projectId) });
      void qc.invalidateQueries({ queryKey: ['client-portal'] });
    },
  });
}

/** POST /client/projects/{id}/change-requests/{request_id}/decision: approves or declines the assessment that was read (`version`). */
export function useDecideRequest(projectId: string, requestId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (d: { version: number; decision: 'approved' | 'declined'; note?: string }) =>
      api<CrItem>(`${base(projectId)}/change-requests/${requestId}/decision`, { method: 'POST', body: JSON.stringify(d) }),
    // Also after a refusal: someone else may have decided, or the milestone moved.
    onSettled: () =>
      Promise.all(
        [key(projectId), ['client-portal'], ['client', 'roadmap', projectId], ['client-notifications']].map((queryKey) =>
          qc.invalidateQueries({ queryKey }),
        ),
      ),
  });
}

/** POST /client/projects/{id}/change-requests/{request_id}/attachments: adds one file to a request already raised. */
export function useUploadAttachment(projectId: string | undefined, requestId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append('file', file);
      return api<CrAttachment>(`${base(projectId!)}/change-requests/${requestId}/attachments`, { method: 'POST', body: form });
    },
    onSettled: () => qc.invalidateQueries({ queryKey: key(projectId, requestId, 'files') }),
  });
}

export function useAddComment(projectId: string | undefined, requestId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: string) =>
      api<CrComment>(`${base(projectId!)}/change-requests/${requestId}/comments`, {
        method: 'POST',
        body: JSON.stringify({ body }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key(projectId, requestId, 'comments') }),
  });
}

/** Files need the auth header, so they are fetched and saved from a blob rather than linked. */
export async function downloadAttachment(projectId: string, requestId: string, file: Pick<CrAttachment, 'id' | 'name'>) {
  const headers = new Headers();
  applyAuth(headers);
  const res = await fetch(`${env.apiBaseUrl}${base(projectId)}/change-requests/${requestId}/attachments/${file.id}/download`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = file.name;
  a.click();
  URL.revokeObjectURL(url);
}
