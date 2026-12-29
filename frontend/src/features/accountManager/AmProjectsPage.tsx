import { paths } from '@/app/routes';
import { useClientPortal } from '@/features/client/clientPortalApi';
import { PortalPending } from '@/features/client/ui';
import { ProjectList } from '@/features/projects/ProjectCardList';
import type { ProjectStatus } from '@/features/projects/types';

// Running work first. Cancelled projects are not in an Account Manager's portfolio.
const STATUSES: ProjectStatus[] = ['active', 'planned', 'on_hold', 'completed'];
const NO_TASKS = { total: 0, completed: 0, overdue: 0 };

/** Projects of the Account Manager: the same project cards as the PM's Projects page, with search and filters. */
export function AmProjectsPage() {
  const query = useClientPortal();
  if (!query.data) return <PortalPending query={query} />;
  const projects = query.data.projects.map((p) => ({
    ...p,
    to: paths.amProject(p.id),
    internal: !!p.internal,
    status: p.status ?? 'planned',
    // FE-58: the server's task counts, not the published status-report progress.
    percent: p.taskStats?.progress_percent ?? null,
    tasks: p.taskStats ?? NO_TASKS,
  }));
  return <ProjectList projects={projects} statuses={STATUSES} progressLabel="Task completion" />;
}
