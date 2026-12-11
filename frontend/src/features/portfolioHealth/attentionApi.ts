import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/shared/api/client';

export type AttentionType = 'decision' | 'nudge' | 'client_answer';
/** Items are created and edited as open or communicated; resolved is final and has its own call. */
export type AttentionState = 'open' | 'communicated' | 'resolved';

export const MAX_ATTENTION_TEXT = 500;

/** Mirrors backend AttentionItemOut (app/attention/schemas.py). */
export interface AttentionItem {
  id: string;
  project_id: string;
  text: string;
  type: AttentionType;
  state: AttentionState;
  created_by: { id: string; name: string; email: string } | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  resolved_by: { id: string; name: string; email: string } | null;
  version: number;
}

/** GET /projects/{id}/attention-items: open + communicated first, then resolved of the last 14 days. */
export interface AttentionList {
  items: AttentionItem[];
  /** Open + communicated; the limit counts these. */
  open_count: number;
  limit: number;
  /** True only for the PM who leads this project. */
  can_edit: boolean;
}

export interface AttentionInput {
  text: string;
  type: AttentionType;
  state: 'open' | 'communicated';
}

export const attentionKey = (projectId: string) => ['projects', 'attention-items', projectId] as const;

export const useAttentionItems = (projectId: string) =>
  useQuery({
    queryKey: attentionKey(projectId),
    queryFn: () => api<AttentionList>(`/projects/${projectId}/attention-items`),
    staleTime: 15_000,
  });

/** Reloads the card and the overview (its counts and verdicts include open attention items). */
function useRefresh(projectId: string) {
  const qc = useQueryClient();
  return () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: attentionKey(projectId) }),
      qc.invalidateQueries({ queryKey: ['portfolio-health', 'overview'] }),
    ]);
}

/** POST: lead PM only; 409 ATTENTION_LIMIT at 5 open + communicated. */
export const useAddAttention = (projectId: string) => {
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (input: AttentionInput) =>
      api<AttentionItem>(`/projects/${projectId}/attention-items`, { method: 'POST', body: JSON.stringify(input) }),
    onSettled: refresh,
  });
};

/** PATCH: send the item's version plus what changes; 409 once resolved or when changed by someone else. */
export const useUpdateAttention = (projectId: string) => {
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: ({ item, input }: { item: AttentionItem; input: Partial<AttentionInput> }) =>
      api<AttentionItem>(`/projects/${projectId}/attention-items/${item.id}`, { method: 'PATCH', body: JSON.stringify({ version: item.version, ...input }) }),
    onSettled: refresh,
  });
};

/** POST .../resolve: final, no reopening. */
export const useResolveAttention = (projectId: string) => {
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (item: AttentionItem) =>
      api<AttentionItem>(`/projects/${projectId}/attention-items/${item.id}/resolve`, { method: 'POST', body: JSON.stringify({ version: item.version }) }),
    onSettled: refresh,
  });
};
