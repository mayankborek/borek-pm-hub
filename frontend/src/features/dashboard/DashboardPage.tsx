import { useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { Icon } from '@/features/client/icons';
import { ProjectCreateDialog } from '@/features/projects/ProjectCreateDialog';
import { STATUS_LABEL, formatDate, healthOf, todayIso } from '@/features/projects/projectUi';
import { parseApiError, useProjects } from '@/features/projects/projectsApi';
import type { Project } from '@/features/projects/types';
import { Due } from '@/features/tasks/MyWorkPage';
import { useTaskLink } from '@/features/tasks/taskLink';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useDashboard, type DashboardProject, type PmDashboard } from './dashboardApi';
import '@/shared/ui/cardLink.css';
import '@/features/tasks/myWork.css';
import './dashboard.css';

const PROJECT_ROWS = 4;
const TASK_ROWS = 6;
const HEALTH_TONE = { 'On Track': 'done', 'At Risk': 'warn', 'Off Track': 'blocked' } as const;

/** PM dashboard. Same look as the developer dashboard (MyWorkPage): tiles, list and rows come from myWork.css. */
export function DashboardPage() {
  const { t } = usePrefs();
  const dashboard = useDashboard();
  const projects = useProjects();
  const [creating, setCreating] = useState(false);
  const newProject = <button type="button" className="btn" onClick={() => setCreating(true)}>{t('Create New Project')}</button>;

  return (
    <section className="page-body workdesk pm-desk" aria-labelledby="pm-desk-title">
      <header className="workdesk-heading">
        <h2 id="pm-desk-title">{t('Your delivery priorities')}</h2>
        {newProject}
      </header>
      {dashboard.isPending ? (
        <LoadingState title={t('Loading your dashboard')} text={t('Fetching project metrics and items that need attention.')} />
      ) : dashboard.isError ? (
        <ErrorState title={t('We couldn’t load your dashboard')} text={parseApiError(dashboard.error).message} onRetry={() => void dashboard.refetch()} />
      ) : dashboard.data.projects.length === 0 ? (
        <EmptyState title={t('No projects yet')} text={t('Create a project to start tracking work, delivery, and attention items for your team.')} action={newProject} />
      ) : (
        <DashboardBody data={dashboard.data} details={projects.data?.items ?? []} />
      )}
      {creating && <ProjectCreateDialog onClose={() => setCreating(false)} />}
    </section>
  );
}

function DashboardBody({ data, details }: { data: PmDashboard; details: Project[] }) {
  const { t } = usePrefs();
  const byId = new Map(details.map((p) => [p.id, p]));
  const tiles = [
    { label: 'Total projects', value: data.projects_total, to: paths.projects },
    { label: 'Active projects', value: data.active_projects, to: `${paths.projects}?status=active` },
    { label: 'Overdue tasks', value: data.summary.overdue, to: paths.overdueTasks, tone: data.summary.overdue ? 'late' : undefined },
    { label: 'Blocked tasks', value: data.summary.blocked, to: paths.blockedTasks },
  ];
  return (
    <>
      <dl className="workdesk-summary" aria-label={t('Metrics overview')}>
        {tiles.map((tile) => (
          <div className="card-link-area" key={tile.label}>
            <dt><Link className="card-link-cover" to={tile.to}>{t(tile.label)}</Link></dt>
            <dd className={tile.tone}>{tile.value}</dd>
          </div>
        ))}
      </dl>
      <div className="pm-desk-columns">
        <AttentionList data={data} />
        <NextActions data={data} />
        <section className="workdesk-list pm-desk-projects" aria-labelledby="pm-desk-projects">
          <div className="workdesk-controls">
            <h3 id="pm-desk-projects">{t('Projects at a glance')}</h3>
            <Link className="pm-desk-link" to={paths.projects}>{t('View all projects')}</Link>
          </div>
          {data.projects.slice(0, PROJECT_ROWS).map((p) => <ProjectRow key={p.id} p={p} detail={byId.get(p.id)} />)}
        </section>
      </div>
    </>
  );
}

type View = 'all' | 'overdue' | 'blocked';

function AttentionList({ data }: { data: PmDashboard }) {
  const { t } = usePrefs();
  const taskLink = useTaskLink();
  const [view, setView] = useState<View>('all');
  const blockedIds = new Set(data.blocked.items.map((x) => x.id));
  const tasks = {
    all: [...data.blocked.items, ...data.overdue.items.filter((x) => !blockedIds.has(x.id))],
    overdue: data.overdue.items,
    blocked: data.blocked.items,
  }[view].slice(0, TASK_ROWS);

  return (
    <section className="workdesk-list" aria-labelledby="pm-desk-attention">
      <div className="workdesk-controls">
        <h3 id="pm-desk-attention">{t('Needs attention')}</h3>
        <nav className="workdesk-views" aria-label={t('Filter tasks')}>
          {([['all', 'All tasks'], ['overdue', 'Overdue'], ['blocked', 'Blocked']] as const).map(([key, label]) => (
            <button key={key} type="button" aria-pressed={view === key} onClick={() => setView(key)}>{t(label)}</button>
          ))}
        </nav>
      </div>
      {tasks.length === 0 ? (
        <p className="pm-desk-note">{t('Nothing is blocked or overdue. Nice work.')}</p>
      ) : tasks.map((task) => (
        <article className="workdesk-card pm-desk-row" key={task.id}>
          <div className="workdesk-task-info">
            <Link className="workdesk-task" {...taskLink(task.id)}><strong>{task.title}</strong></Link>
            <div className="workdesk-task-meta"><span className="workdesk-key">{task.key}</span><span>{task.project_name}</span></div>
          </div>
          <span className={`workdesk-status is-${task.status.category}`}><i aria-hidden="true" />{t(task.status.name)}</span>
          <span className="workdesk-priority">{task.assignee?.name ?? t('Unassigned')}</span>
          <Due task={task} />
          <span className="workdesk-open" aria-hidden="true"><Icon name="arrow" /></span>
        </article>
      ))}
      <footer className="workdesk-list-footer">
        {view !== 'blocked' && <Link className="pm-desk-link" to={paths.overdueTasks}>{t('All overdue tasks ({n})', { n: data.overdue.total })}</Link>}
        {view !== 'overdue' && <Link className="pm-desk-link" to={paths.blockedTasks}>{t('All blocked tasks ({n})', { n: data.blocked.total })}</Link>}
      </footer>
    </section>
  );
}

/** The delivery date that falls first, then the most urgent task. */
function NextActions({ data }: { data: PmDashboard }) {
  const { t } = usePrefs();
  const taskLink = useTaskLink();
  const today = todayIso();
  const project = data.projects
    .filter((p) => (p.status === 'active' || p.status === 'planned') && p.target_end_date && p.target_end_date >= today)
    .sort((a, b) => a.target_end_date!.localeCompare(b.target_end_date!))[0];
  const urgent = data.overdue.items[0] ?? data.blocked.items[0];
  return (
    <section className="workdesk-list pm-desk-next" aria-labelledby="pm-desk-next">
      <h3 id="pm-desk-next">{t('Your next actions')}</h3>
      <ul>
        {project && (
          <li className="panel-link">
            <Link className="card-link-cover" to={paths.project(project.id)}>{project.name} · {formatDate(project.target_end_date)}</Link>
            <span>{t('Delivery date approaching. Review project status.')}</span>
          </li>
        )}
        {urgent && (
          <li className="panel-link">
            <Link className="card-link-cover" {...taskLink(urgent.id)}>{urgent.title}</Link>
            <span>{[urgent.project_name, t(urgent.status.name), urgent.due_date && t('Due {date}', { date: formatDate(urgent.due_date) })].filter(Boolean).join(' · ')}</span>
          </li>
        )}
        {!project && !urgent && <li><span>{t('Nothing needs your action right now.')}</span></li>}
      </ul>
    </section>
  );
}

function ProjectRow({ p, detail }: { p: DashboardProject; detail?: Project }) {
  const { t } = usePrefs();
  const planned = p.tasks.total > 0;
  const percent = planned ? Math.round(p.tasks.completion_percent) : 0;
  const health = healthOf({ status: p.status, task_summary: p.tasks } as Project);
  const external = detail?.type === 'external';
  return (
    <article className="workdesk-card pm-desk-row">
      <div className="workdesk-task-info">
        <Link className="workdesk-task" to={paths.project(p.id)}><strong>{p.name}</strong></Link>
        <div className="workdesk-task-meta">
          <span>{[detail && t(external ? 'External' : 'Internal'), detail?.client_organisation?.name, t(p.status === 'active' ? 'Active' : STATUS_LABEL[p.status])].filter(Boolean).join(' · ')}</span>
        </div>
      </div>
      <span className={`workdesk-status${planned ? ` is-${HEALTH_TONE[health]}` : ''}`}><i aria-hidden="true" />{t(planned ? health : 'Unassessed')}</span>
      <span className="pm-desk-progress" title={planned ? t('{done} of {total} tasks complete', { done: p.tasks.completed, total: p.tasks.total }) : t('No eligible tasks planned yet')}>
        <span role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={planned ? percent : undefined} aria-label={t('{name} completion', { name: p.name })}><i style={{ width: `${percent}%` }} /></span>
        {planned ? `${percent}%` : '—'}
      </span>
      <span className="workdesk-muted">{p.target_end_date ? t('Due {date}', { date: formatDate(p.target_end_date) }) : t('Dates to be planned')}</span>
      <span className="workdesk-open" aria-hidden="true"><Icon name="arrow" /></span>
    </article>
  );
}
