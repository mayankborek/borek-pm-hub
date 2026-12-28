import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useUrlFilter } from '@/shared/useUrlFilter';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useProjects } from '@/features/projects/projectsApi';
import { PROJECT_STATUSES, type Project, type ProjectStatus } from '@/features/projects/types';
import { STATUS_LABEL, completionOf, formatDate, healthOf } from '@/features/projects/projectUi';
import { Icon } from '@/features/client/icons';
import './developerProjects.css';

export function DeveloperProjectsPage() {
  const { t } = usePrefs();
  const query = useProjects();
  const [status, setStatus] = useUrlFilter('status', PROJECT_STATUSES);
  const shown = query.data?.items.filter((project) => !status || project.status === status) ?? [];
  return (
    <section className="dev-catalog" aria-labelledby="dev-catalog-title">
      <header className="dev-catalog-heading">
        <div><h2 id="dev-catalog-title">{t('My projects')}</h2></div>
        <select aria-label={t('Filter by status')} value={status} onChange={(event) => setStatus(event.target.value as ProjectStatus | '')}>
          <option value="">{t('All projects')}</option>
          {PROJECT_STATUSES.map((value) => <option key={value} value={value}>{t(STATUS_LABEL[value])}</option>)}
        </select>
      </header>
      {query.isPending ? <LoadingState title="Loading projects" text="Fetching the projects you can access." />
        : query.isError ? <ErrorState title="We couldn’t load your projects" text="Check your connection and try again." onRetry={() => void query.refetch()} />
        : !query.data.items.length ? <EmptyState title="No projects you can access yet" text="When you’re added to a project, it will appear here." />
        : !shown.length ? <EmptyState title="No projects with this status." />
        : <div className="dev-catalog-grid">{shown.map((project) => <ProjectCard key={project.id} project={project} />)}</div>}
    </section>
  );
}

/** One project; the PM's Projects page shows the same card. */
export function ProjectCard({ project }: { project: Project }) {
  const { t } = usePrefs();
  const total = project.task_summary?.total ?? 0;
  const percent = Math.round(completionOf(project));
  const health = total ? healthOf(project) : 'Unassessed';
  const tone = health === 'At Risk' ? 'risk' : health === 'Off Track' ? 'late' : health === 'On Track' ? 'good' : 'neutral';
  const external = project.type === 'external';
  return (
    <article className="dev-project-tile">
      <div className="dev-project-top"><span className="dev-project-symbol" aria-hidden="true"><Icon name={external ? 'briefcase' : 'layers'} /></span><span className="dev-project-code">{project.code}</span><span className={`dev-project-health is-${tone}`}><i aria-hidden="true" />{t(health)}</span></div>
      <h3><Link to={paths.project(project.id)}>{project.name}</Link></h3>
      <p className="dev-project-client">{external ? project.client_organisation?.name ?? t('Client project') : 'Borek'}<span aria-hidden="true"> · </span>{t(external ? 'External' : 'Internal')}</p>
      <div className="dev-project-progress-label"><span>{t('Task completion')}</span><strong>{total ? `${percent}%` : '—'}</strong></div>
      <div className="dev-project-progress" role="progressbar" aria-label={t('{name} completion', { name: project.name })} aria-valuemin={0} aria-valuemax={100} aria-valuenow={total ? percent : undefined}><i style={{ width: `${total ? percent : 0}%` }} /></div>
      <div className="dev-project-task-note"><span>{total ? t('{done} of {total} tasks complete', { done: project.task_summary?.completed ?? 0, total }) : t('No eligible tasks planned yet')}</span>{!!project.task_summary?.overdue && <span className="dev-project-overdue">{t(project.task_summary.overdue === 1 ? '{n} task overdue' : '{n} tasks overdue', { n: project.task_summary.overdue })}</span>}</div>
      <footer><div><span className={`dev-project-status is-${project.status}`}>{t(STATUS_LABEL[project.status])}</span><span className="dev-project-date">{project.target_end_date ? t('Due {date}', { date: formatDate(project.target_end_date) }) : t('Dates to be planned')}</span></div><Link className="dev-project-open" to={paths.project(project.id)} aria-label={`${t('View project')}: ${project.name}`}><span>{t('View project')}</span><Icon name="arrow" /></Link></footer>
    </article>
  );
}
