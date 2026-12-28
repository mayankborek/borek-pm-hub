import { useState } from 'react';
import { useAuth } from '@/features/auth/AuthContext';
import { DeveloperProjectsPage, ProjectCard } from '@/features/developer/DeveloperProjectsPage';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useUrlFilter } from '@/shared/useUrlFilter';
import { STATUS_LABEL } from './projectUi';
import { useProjects } from './projectsApi';
import { PROJECT_STATUSES, type ProjectStatus } from './types';
import { ProjectCreateDialog } from './ProjectCreateDialog';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import './pmProjects.css';

// The order a PM looks for them in: running work first.
const STATUS_TABS: ProjectStatus[] = ['active', 'planned', 'on_hold', 'completed', 'cancelled'];

export function ProjectsPage() {
  const { user } = useAuth();
  return user?.role === 'developer' ? <DeveloperProjectsPage /> : <PmProjectsPage />;
}

/** PM project list: the developer's project cards, with status tabs and search. */
function PmProjectsPage() {
  const { t } = usePrefs();
  // In the URL, so the dashboard's "Active projects" tile opens this list already filtered.
  const [status, setStatus] = useUrlFilter('status', PROJECT_STATUSES);
  const [createOpen, setCreateOpen] = useState(false);
  const { data, isPending, isError, refetch } = useProjects();
  const projects = data?.items ?? [];
  const shown = status ? projects.filter((p) => p.status === status) : projects;
  const newProject = <button className="btn" type="button" onClick={() => setCreateOpen(true)}>{t('Create New Project')}</button>;

  return (
    <section className="page-body pm-desk dev-catalog" aria-labelledby="pm-projects-title">
      {isPending ? (
        <LoadingState title="Loading projects" text="Fetching the projects you can access." />
      ) : isError ? (
        <ErrorState title="We couldn’t load your projects" text="Check your connection and try again." onRetry={() => void refetch()} />
      ) : !projects.length ? (
        <EmptyState title="No projects yet" text="Create a project to start tracking work and delivery for your team." action={newProject} />
      ) : (
        <>
          <div className="pm-projects-bar" aria-labelledby="pm-projects-title">
            <h2 id="pm-projects-title">{t('Projects')}</h2>
            <label className="pm-project-status-filter"><select aria-label={t('Filter by status')} value={status} onChange={(event) => setStatus(event.target.value as typeof status)}>
              {(['', ...STATUS_TABS] as const).map((value) => <option key={value} value={value}>{t(value ? STATUS_LABEL[value] : 'All')} · {value ? projects.filter((p) => p.status === value).length : projects.length}</option>)}
            </select></label>
            {newProject}
          </div>
          {shown.length ? (
            <div className="dev-catalog-grid">{shown.map((p) => <ProjectCard key={p.id} project={p} />)}</div>
          ) : (
            <EmptyState title="No projects with this status." />
          )}
        </>
      )}
      {createOpen && <ProjectCreateDialog onClose={() => setCreateOpen(false)} />}
    </section>
  );
}
