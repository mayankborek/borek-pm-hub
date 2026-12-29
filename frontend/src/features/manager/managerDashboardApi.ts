import { useQuery } from '@tanstack/react-query';
import { api } from '@/shared/api/client';
import { CR_UPDATE } from '@/features/client/portalMapper';
import type { ProjectStatus } from '@/features/projects/types';
import type { ClientHealth, MilestoneState } from '@/features/client/types';

/** GET /manager/dashboard (KPIs, milestones due soon, delivery events) and GET /portfolio (the project cards). Only the fields the screen uses. */
interface ProjectRef {
  id: string;
  code: string;
  name: string;
}
export interface DashboardMilestone {
  id: string;
  code: string;
  name: string;
  due_date: string;
  state: MilestoneState;
  project: ProjectRef;
}
export interface DeliveryEvent {
  kind: 'report' | 'change_request' | 'milestone' | 'requirement';
  project: ProjectRef;
  title: string;
  occurred_at: string;
  entity_id: string;
  status: string | null;
}
interface Dashboard {
  today: string;
  kpis: { active_projects: number; shared_reports: number; upcoming_milestones: number; requests_in_review: number };
  upcoming_milestones: DashboardMilestone[];
  updates: DeliveryEvent[];
}
export interface PortfolioProject {
  id: string;
  code: string;
  name: string;
  status: ProjectStatus;
  target_end_date: string | null;
  client_organisation: { id: string; name: string } | null;
  rag: 'green' | 'amber' | 'red' | null;
  tasks: { total: number; completed: number; overdue: number };
  overall_progress: number | null;
  progress: { percent: number } | null;
  next_milestone: { name: string } | null;
}

export const RAG_HEALTH: Record<NonNullable<PortfolioProject['rag']>, ClientHealth> = { green: 'on_track', amber: 'at_risk', red: 'off_track' };

const MAX_PAGE_SIZE = 200;

/** Every project the Manager oversees, internal ones included. */
export const useManagerDashboard = () =>
  useQuery({
    queryKey: ['manager-dashboard'],
    queryFn: async () => {
      const [dashboard, portfolio] = await Promise.all([
        api<Dashboard>('/manager/dashboard'),
        api<{ items: PortfolioProject[] }>(`/portfolio?stage=active&page_size=${MAX_PAGE_SIZE}`),
      ]);
      return { ...dashboard, projects: portfolio.items };
    },
    refetchInterval: 10_000,
    refetchOnWindowFocus: true,
  });

/** Every project, closed ones included. The portfolio has the figures but not the type, so that comes from the project list. */
export const useManagerProjects = () =>
  useQuery({
    queryKey: ['manager-projects'],
    queryFn: async () => {
      const [portfolio, list] = await Promise.all([
        api<{ items: PortfolioProject[] }>(`/portfolio?page_size=${MAX_PAGE_SIZE}`),
        api<{ items: { id: string; type: string }[] }>(`/projects?page_size=${MAX_PAGE_SIZE}`),
      ]);
      const internal = new Set(list.items.filter((p) => p.type === 'internal').map((p) => p.id));
      return portfolio.items.map((p) => ({ ...p, internal: internal.has(p.id) }));
    },
    refetchInterval: 60_000,
  });

/** What a delivery event says, built here from `kind` and `status` (the same wording the client portal uses). */
export function eventHeadline(e: DeliveryEvent): string {
  switch (e.kind) {
    case 'report':
      return 'New report shared';
    case 'milestone':
      return e.status === 'done' ? 'Milestone reached' : 'Milestone schedule published';
    case 'requirement':
      return e.status === 'awaiting_acceptance' ? 'A requirement is waiting for your answer' : 'A requirement was answered';
    case 'change_request':
      return CR_UPDATE[e.status ?? 'pending'] ?? 'Change request updated';
  }
}
