import { paths } from '@/app/routes';
import { PortalPending } from '@/features/client/ui';
import { ProjectList } from '@/features/projects/ProjectCardList';
import type { ProjectStatus } from '@/features/projects/types';
import { RAG_HEALTH, useManagerProjects } from './managerDashboardApi';

// Running work first. A Manager sees cancelled projects too.
const STATUSES: ProjectStatus[] = ['active', 'planned', 'on_hold', 'completed', 'cancelled'];

/** Every project, as the Account Manager's project cards. Progress is the same figure as on the Manager's overview. */
export function ManagerProjectsPage() {
  const query = useManagerProjects();
  if (!query.data) return <PortalPending query={query} />;
  const projects = query.data.map((p) => ({
    id: p.id,
    code: p.code,
    name: p.name,
    to: paths.managerProject(p.id),
    organisation: p.client_organisation?.name,
    internal: p.internal,
    status: p.status,
    health: p.rag && RAG_HEALTH[p.rag],
    dueDate: p.target_end_date,
    percent: p.overall_progress,
    tasks: p.tasks,
  }));
  return <ProjectList projects={projects} statuses={STATUSES} progressLabel="Overall progress" />;
}
