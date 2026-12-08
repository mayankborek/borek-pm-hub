import { useMutation, useQueries, useQueryClient } from '@tanstack/react-query';
import { api } from '@/shared/api/client';

export type ClientStatus = 'happy' | 'neutral' | 'at_risk' | 'unknown';
export type BlockerStatus = 'no_blockers' | 'to_discuss' | 'blocker' | 'resolved';

export const MAX_CLIENT_REASON = 200;
export const MAX_BLOCKER_NOTE = 1000;

/** Mirrors backend PartStamp (app/portfolio_health/schemas.py): who saved this part last; both null = never saved. */
interface PartStamp {
  updated_at: string | null;
  updated_by: { id: string; name: string; email: string } | null;
  /** Never saved, or not saved for 14 days or more. */
  stale: boolean;
}

/** GET /projects/{id}/client-status */
export interface ClientStatusData extends PartStamp {
  project_id: string;
  client_status: ClientStatus;
  client_reason: string | null;
  /** Shared by both parts of the board; sent back on save (0 = never saved). */
  version: number;
  can_edit: boolean;
}

export interface BoardMember {
  id: string;
  name: string;
  email: string;
  project_role: string;
}

/** GET /projects/{id}/team-blocker */
export interface TeamBlockerData extends PartStamp {
  project_id: string;
  members: BoardMember[];
  no_developer: boolean;
  blocker_status: BlockerStatus;
  blocker_note: string | null;
  version: number;
  can_edit: boolean;
}

export interface ClientStatusInput {
  client_status: ClientStatus;
  client_reason: string | null;
}
export interface TeamBlockerInput {
  blocker_status: BlockerStatus;
  blocker_note: string | null;
}

export const boardKeys = {
  client: (projectId: string) => ['projects', 'status-board', 'client', projectId] as const,
  team: (projectId: string) => ['projects', 'status-board', 'team', projectId] as const,
};

/** The board of every project in the list, in the same order: one pair of reads per project, on the same keys the saves refresh. */
export function useBoards(projectIds: string[]) {
  const client = useQueries({
    queries: projectIds.map((id) => ({ queryKey: boardKeys.client(id), queryFn: () => api<ClientStatusData>(`/projects/${id}/client-status`), staleTime: 15_000 })),
  });
  const team = useQueries({
    queries: projectIds.map((id) => ({ queryKey: boardKeys.team(id), queryFn: () => api<TeamBlockerData>(`/projects/${id}/team-blocker`), staleTime: 15_000 })),
  });
  return projectIds.map((id, i) => ({ id, client: client[i], team: team[i] }));
}

/** Both parts share one version, so after either save (or a 409) both are read again. */
function useRefreshBoard(projectId: string) {
  const qc = useQueryClient();
  return () => Promise.all([qc.invalidateQueries({ queryKey: boardKeys.client(projectId) }), qc.invalidateQueries({ queryKey: boardKeys.team(projectId) })]);
}

/** PUT /projects/{id}/client-status: lead PM only; saving stamps the part even when nothing changed. */
export const useSaveClientStatus = (projectId: string) => {
  const refresh = useRefreshBoard(projectId);
  return useMutation({
    mutationFn: ({ version, input }: { version: number; input: ClientStatusInput }) =>
      api<ClientStatusData>(`/projects/${projectId}/client-status`, { method: 'PUT', body: JSON.stringify({ version, ...input }) }),
    onSettled: refresh,
  });
};

/** PATCH /projects/{id}/team-blocker: lead PM only. */
export const useSaveTeamBlocker = (projectId: string) => {
  const refresh = useRefreshBoard(projectId);
  return useMutation({
    mutationFn: ({ version, input }: { version: number; input: TeamBlockerInput }) =>
      api<TeamBlockerData>(`/projects/${projectId}/team-blocker`, { method: 'PATCH', body: JSON.stringify({ version, ...input }) }),
    onSettled: refresh,
  });
};
