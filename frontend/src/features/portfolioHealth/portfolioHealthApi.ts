import { keepPreviousData, useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/shared/api/client';
import { qs } from '@/features/projects/projectsApi';

export type ClientStatus = 'happy' | 'neutral' | 'at_risk' | 'unknown';
export type BlockerStatus = 'no_blockers' | 'to_discuss' | 'blocker' | 'resolved';

/** What the Portfolio Health sections need of a project; they come from the roadmap lanes. */
export interface ProjectRef {
  id: string;
  code: string;
  name: string;
  /** The client organisation's name, when the project has one. */
  client?: string | null;
}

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

export type RoadmapMarker = 'reached' | 'ahead' | 'late';
export type RoadmapType = 'internal' | 'external';

/** Mirrors backend LanePhase (app/portfolio_health/schemas.py): `progress` is the darker share of the bar. */
export interface LanePhase {
  id: string;
  name: string;
  start_date: string;
  end_date: string;
  status: string;
  is_late: boolean;
  progress: number | null;
  milestones_total: number;
  milestones_done: number;
}

export interface LaneMilestone {
  id: string;
  code: string;
  name: string;
  due_date: string;
  /** Null once its phase was deleted: the milestone stays, without a phase. */
  phase_id: string | null;
  state: string;
  marker: RoadmapMarker;
  progress: number | null;
}

/** Mirrors backend RoadmapLane: one per project the user may see. */
export interface RoadmapLane {
  project_id: string;
  code: string;
  name: string;
  status: string;
  project_type: RoadmapType;
  client_organisation: { id: string; name: string } | null;
  /** Actual progress 0-100; null = no milestones. */
  progress: number | null;
  /** Share of the timeline already passed, 0-100; null without dates. */
  planned_progress: number | null;
  timeline_start: string | null;
  timeline_end: string | null;
  /** False: show "No dates yet". */
  has_dates: boolean;
  phases: LanePhase[];
  milestones: LaneMilestone[];
}

/** GET /portfolio-health/roadmap */
export interface PortfolioRoadmap {
  /** For the red "today" line. */
  today: string;
  range_start: string;
  range_end: string;
  projects: RoadmapLane[];
}

export interface RoadmapQuery {
  months?: 3 | 6 | 12;
  type?: RoadmapType;
  from?: string;
  to?: string;
}

/** The visible projects as lanes: Manager all, Account Manager their clients', PM the ones they lead. Also the Portfolio Health project list. */
export const useRoadmap = (query: RoadmapQuery = {}) =>
  useQuery({
    queryKey: ['portfolio-health', 'roadmap', query] as const,
    queryFn: () => api<PortfolioRoadmap>(`/portfolio-health/roadmap${qs({ months: query.months, type: query.type, from: query.from, to: query.to })}`),
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });

/** The task figures of GET /projects/{id}/task-stats that the summary adds up. */
interface TaskCounts {
  open: number;
  overdue: number;
  /** Tasks in a blocked status: "on hold". */
  blocked: number;
}

/** Open, on-hold and past-due tasks added up over the projects; null until every readable project answered. Tasks keep no history, so these are today's figures. */
export function useTaskTotals(projectIds: string[]) {
  const results = useQueries({
    queries: projectIds.map((id) => ({ queryKey: ['projects', 'task-stats', id] as const, queryFn: () => api<TaskCounts>(`/projects/${id}/task-stats`), staleTime: 30_000, retry: false })),
  });
  if (results.some((r) => r.isPending)) return null;
  const ok = results.flatMap((r) => (r.data ? [r.data] : []));
  return { open: ok.reduce((n, c) => n + c.open, 0), onHold: ok.reduce((n, c) => n + c.blocked, 0), overdue: ok.reduce((n, c) => n + c.overdue, 0) };
}
