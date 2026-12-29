import { paths } from '@/app/routes';
import { ProjectList } from '@/features/projects/ProjectCardList';
import type { ProjectStatus } from '@/features/projects/types';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { nextMilestone, useClientPortal } from './clientPortalApi';
import { PortalPending } from './ui';

const STATUSES: ProjectStatus[] = ['active', 'completed'];

/** The client's projects, as the staff's project cards, with what a client sees: published progress and the next milestone. */
export function ClientProjectsPage() {
  const { t } = usePrefs();
  const query = useClientPortal();
  if (!query.data) return <PortalPending query={query} />;
  const { projects, today } = query.data;
  const cards = projects.map((p) => {
    const next = nextMilestone(p, today);
    const manager = p.projectManager ?? p.publishedBy?.name;
    return {
      id: p.id,
      code: p.code,
      name: p.name,
      to: paths.clientProject(p.id),
      subtitle: manager ? t('Project Manager: {name}', { name: manager }) : t('No Project Manager assigned yet'),
      status: (p.progress ?? 0) >= 100 ? ('completed' as const) : ('active' as const),
      health: p.health,
      dueDate: p.dueDate,
      percent: p.progress,
      note: next ? t('Next milestone: {name}', { name: next.name }) : t('No upcoming milestones'),
    };
  });
  return <ProjectList projects={cards} statuses={STATUSES} progressLabel="Overall progress" />;
}
