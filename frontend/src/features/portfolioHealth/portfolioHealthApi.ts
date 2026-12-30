import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, applyAuth } from '@/shared/api/client';
import { env } from '@/shared/config/env';
import type { CrStatus } from '@/features/client/changeRequestsApi';
import { qs } from '@/features/projects/projectsApi';

export type ClientStatus = 'happy' | 'neutral' | 'at_risk' | 'unknown';
export type BlockerStatus = 'no_blockers' | 'to_discuss' | 'blocker' | 'resolved';
export type RoadmapType = 'internal' | 'external';
/** The project type picked on the page: `all` sends no filter. */
export type TypeFilter = RoadmapType | 'all';
const typeParam = (type: TypeFilter | undefined) => (type === 'all' ? undefined : type);

/** What the attention cards need of a project. */
export interface ProjectRef {
  id: string;
  code: string;
  name: string;
  /** The client organisation's name, when the project has one. */
  client?: string | null;
}

export const MAX_CLIENT_REASON = 200;
export const MAX_BLOCKER_NOTE = 1000;

interface Person {
  id: string;
  name: string;
  email: string;
}

export interface BoardMember extends Person {
  project_role: string;
}

// --- GET /portfolio-health (BE-06): every visible project with its verdict, in one call ---------

export type HealthLevel = 'needs_intervention' | 'needs_attention' | 'on_track';
export type HealthReasonCode =
  | 'rag_red'
  | 'client_at_risk'
  | 'blocker'
  | 'milestone_late'
  | 'behind_plan'
  | 'rag_amber'
  | 'blocker_to_discuss'
  | 'no_developer'
  | 'tasks_past_due'
  | 'attention_items_open'
  | 'client_status_stale'
  | 'blocker_status_stale';

export interface HealthReason {
  code: HealthReasonCode;
  level: HealthLevel;
  /** milestone_late: the codes; behind_plan: the gap in points; counts for past due / attention items. */
  detail: string | null;
}

export interface HealthTasks {
  open: number;
  on_hold: number;
  past_due: number;
}

/** Mirrors backend ProjectHealthRow (app/portfolio_health/schemas.py). */
export interface HealthRow {
  project_id: string;
  code: string;
  name: string;
  status: string;
  project_type: RoadmapType;
  client_organisation: { id: string; name: string } | null;
  leads: Person[];
  rag: 'green' | 'amber' | 'red' | null;
  rag_date: string | null;
  /** Actual progress 0-100 (null = no tasks). */
  progress: number | null;
  /** Where it should be today, 0-100 (null = no dates). */
  planned_progress: number | null;
  timeline_start: string | null;
  timeline_end: string | null;
  current_phase: { id: string; name: string; start_date: string; end_date: string; status: string; progress: number | null } | null;
  tasks: HealthTasks;
  next_milestone: { id: string; code: string; name: string; due_date: string; state: string } | null;
  late_milestones: number;
  /** Internal projects have no client: the server never marks their client part stale. */
  client: { status: ClientStatus; reason: string | null; updated_at: string | null; updated_by: Person | null; stale: boolean };
  team: {
    members: BoardMember[];
    no_developer: boolean;
    blocker_status: BlockerStatus;
    blocker_note: string | null;
    updated_at: string | null;
    updated_by: Person | null;
    stale: boolean;
  };
  attention_items_open: number;
  change_requests_waiting: number;
  /** Shared by both parts of the board; sent back on save (0 = never saved). */
  board_version: number;
  /** True only for the PM who leads this project. */
  can_edit: boolean;
  health: { level: HealthLevel; reasons: HealthReason[] };
}

export interface HealthSummary {
  projects: number;
  by_health: Record<HealthLevel, number>;
  tasks: HealthTasks;
  client_at_risk: number;
  blockers: number;
  to_discuss: number;
  /** Active projects without a developer. */
  no_developer: number;
  stale_boards: number;
  late_milestones: number;
  attention_items_open: number;
  change_requests_waiting: number;
}

export interface PortfolioHealth {
  today: string;
  summary: HealthSummary;
  /** Worst first; completed projects last. */
  projects: HealthRow[];
}

const healthKey = ['portfolio-health', 'overview'] as const;

/** One call for the whole page: rows, verdicts, status board parts, task counts and the summary. */
export const usePortfolioHealth = (type: TypeFilter) =>
  useQuery({
    queryKey: [...healthKey, type] as const,
    queryFn: () => api<PortfolioHealth>(`/portfolio-health${qs({ type: typeParam(type) })}`),
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });

/** After any save on the page the verdicts may change: read the overview (and blocked tasks) again. */
export function useRefreshHealth() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ['portfolio-health'] });
}

// --- saving the status board (BE-03) ---------------------------------------------------------------

export interface ClientStatusInput {
  client_status: ClientStatus;
  client_reason: string | null;
}
export interface TeamBlockerInput {
  blocker_status: BlockerStatus;
  blocker_note: string | null;
}

/** PUT /projects/{id}/client-status: lead PM only; saving stamps the part even when nothing changed. */
export const useSaveClientStatus = (projectId: string) => {
  const refresh = useRefreshHealth();
  return useMutation({
    mutationFn: ({ version, input }: { version: number; input: ClientStatusInput }) =>
      api(`/projects/${projectId}/client-status`, { method: 'PUT', body: JSON.stringify({ version, ...input }) }),
    onSettled: refresh,
  });
};

/** PATCH /projects/{id}/team-blocker: lead PM only. */
export const useSaveTeamBlocker = (projectId: string) => {
  const refresh = useRefreshHealth();
  return useMutation({
    mutationFn: ({ version, input }: { version: number; input: TeamBlockerInput }) =>
      api(`/projects/${projectId}/team-blocker`, { method: 'PATCH', body: JSON.stringify({ version, ...input }) }),
    onSettled: refresh,
  });
};

// --- GET /portfolio-health/blocked-tasks ------------------------------------------------------------

export type BlockedCategory = 'waiting_on_client' | 'no_resource' | 'access_or_dependency' | 'other';

export interface BlockedTask {
  id: string;
  key: string;
  title: string;
  project: { id: string; code: string; name: string };
  status: string;
  blocked_category: BlockedCategory | null;
  blocked_reason: string | null;
  blocked_at: string | null;
  assignee: Person | null;
  due_date: string | null;
}

export interface BlockedTasks {
  items: BlockedTask[];
  total: number;
  page: number;
  page_size: number;
  /** Per category before the category filter (null counted as other). */
  by_category: Record<string, number>;
}

/** Longest blocked first, across the visible projects of this tab. */
export const useBlockedTasks = (type: TypeFilter, category: BlockedCategory | null) =>
  useQuery({
    queryKey: ['portfolio-health', 'blocked-tasks', type, category] as const,
    queryFn: () => api<BlockedTasks>(`/portfolio-health/blocked-tasks${qs({ type: typeParam(type), category: category ?? undefined, page_size: 100 })}`),
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });

// --- GET /portfolio-health/pdf (BE-08) --------------------------------------------------------------

/** Downloads need the auth header, so the PDF is fetched as a blob; the file name comes from the server. */
export async function downloadPortfolioPdf(type: TypeFilter) {
  const headers = new Headers();
  applyAuth(headers);
  const res = await fetch(`${env.apiBaseUrl}/portfolio-health/pdf${qs({ type: typeParam(type) })}`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText, await res.json().catch(() => undefined));
  const name = /filename="?([^";]+)"?/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? 'portfolio-overview.pdf';
  const url = URL.createObjectURL(await res.blob());
  Object.assign(document.createElement('a'), { href: url, download: name }).click();
  URL.revokeObjectURL(url);
}

// --- GET /portfolio-health/roadmap (BE-07): the milestone timeline -------------------------------------

export type RoadmapMarker = 'reached' | 'ahead' | 'late';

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
  /** Done / all tasks of the project, 0-100, from the server's one shared rule; null = no tasks. */
  progress: number | null;
  tasks_total: number;
  tasks_done: number;
  /** Share of the timeline already passed, 0-100; null without dates. */
  planned_progress: number | null;
  timeline_start: string | null;
  timeline_end: string | null;
  /** False: show "No dates yet". */
  has_dates: boolean;
  phases: LanePhase[];
  milestones: LaneMilestone[];
  /** From here on independent of the shown period. Every phase in progress: several when they run in parallel. */
  current_phases: LanePhase[];
  next_phase: LanePhase | null;
  phases_total: number;
  phases_completed: number;
  /** The first open milestone due today or later. */
  next_milestone: LaneMilestone | null;
  late_milestones: number;
  signals: RoadmapSignals;
}

/** What is in the way, each kind on its own. Null: this person may not see that kind in the project. */
export interface RoadmapSignals {
  /** blocked_tasks + team_issues; change requests are never part of it. */
  blockers: number | null;
  blocked_tasks: number | null;
  team_issues: number | null;
  changes_in_review: number | null;
  changes_declined: number | null;
  team_status: BlockerStatus;
}

export interface RoadmapMilestone extends LaneMilestone {
  deliverable: string | null;
  original_due_date: string | null;
  phase_name: string | null;
  overdue: boolean;
  tasks_total: number;
  tasks_done: number;
  blocked_tasks: number | null;
  owner: Person | null;
}

export interface RoadmapPhaseDetail extends LanePhase {
  tasks_total: number;
  tasks_done: number;
  milestones: RoadmapMilestone[];
}

export interface RoadmapIssue {
  id: string;
  code: string;
  title: string;
  status: 'open' | 'in_progress' | 'resolved' | 'closed';
  priority: string | null;
  owner: Person | null;
  due_date: string | null;
  overdue: boolean;
  created_at: string;
}

export interface RoadmapChange {
  id: string;
  code: string;
  title: string;
  status: CrStatus;
  /** When it got this status. */
  since: string;
  submitted_by: Person;
  decided_by: Person | null;
  decision_note: string | null;
}

/** GET /portfolio-health/roadmap/{project_id}: one row, opened. Null lists: not visible to this person. */
export interface RoadmapDetail {
  project_id: string;
  progress: number | null;
  tasks_total: number;
  tasks_done: number;
  signals: RoadmapSignals;
  phases: RoadmapPhaseDetail[];
  unphased_milestones: RoadmapMilestone[];
  upcoming: RoadmapMilestone[];
  blocked_tasks: BlockedTask[] | null;
  team_issues: RoadmapIssue[] | null;
  team_status: { status: BlockerStatus; note: string | null; updated_at: string | null; updated_by: Person | null };
  changes_in_review: RoadmapChange[] | null;
  changes_declined: RoadmapChange[] | null;
}

/** Loaded when a row is opened. */
export const useRoadmapDetail = (projectId: string) =>
  useQuery({
    queryKey: ['portfolio-health', 'roadmap', 'detail', projectId] as const,
    queryFn: () => api<RoadmapDetail>(`/portfolio-health/roadmap/${projectId}`),
    staleTime: 15_000,
  });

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
  type?: TypeFilter;
  from?: string;
  to?: string;
}

/** The visible projects as lanes: Manager all, Account Manager their clients', PM the ones they lead. */
export const useRoadmap = (query: RoadmapQuery = {}) =>
  useQuery({
    queryKey: ['portfolio-health', 'roadmap', query] as const,
    queryFn: () => api<PortfolioRoadmap>(`/portfolio-health/roadmap${qs({ months: query.months, type: typeParam(query.type), from: query.from, to: query.to })}`),
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });

export interface RoadmapTask {
  id: string;
  kind: 'task' | 'milestone';
  title: string;
  project_id: string;
  assignee_id: string | null;
  assignee_name: string | null;
  status: string | null;
  status_category: string | null;
  start_date: string | null;
  due_date: string | null;
  overdue: boolean;
}

/** The tasks behind the roadmap when a week or own dates are shown: those running in these dates, and those without dates. */
export const useRoadmapTasks = (dates: { from: string; to: string }, enabled: boolean) =>
  useQuery({
    queryKey: ['portfolio-health', 'tasks', dates.from, dates.to] as const,
    queryFn: () => api<{ activities: RoadmapTask[] }>(`/weekly-view${qs({ start: dates.from, end: dates.to })}`),
    select: (d) => d.activities.filter((a) => a.kind === 'task'),
    enabled,
    staleTime: 15_000,
  });
