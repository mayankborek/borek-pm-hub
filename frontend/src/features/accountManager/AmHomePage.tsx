import { useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { FilterSelect } from '@/shared/ui/FilterSelect';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { longDate } from '@/features/client/format';
import { nextMilestone, upcomingMilestones, useClientPortal } from '@/features/client/clientPortalApi';
import { Icon } from '@/features/client/icons';
import { PortalPending } from '@/features/client/ui';
import type { ClientPortalData, ClientProject, WorkItem } from '@/features/client/types';
import type { TaskStats } from '@/features/projects/taskStatsApi';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import { Due } from '@/features/tasks/MyWorkPage';
import { HealthChip, TaskProgress } from './AmProjectParts';
import '@/shared/ui/cardLink.css';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import './amDesk.css';

const PROJECT_ROWS = 6;
const TASK_ROWS = 6;
const ACTION_ROWS = 4;

interface ProjectTask {
  p: ClientProject;
  task: WorkItem;
}

/** Account Manager dashboard. Same look as the PM dashboard (DashboardPage): tiles, lists and rows come from myWork.css and dashboard.css. */
export function AmHomePage() {
  const { t } = usePrefs();
  const query = useClientPortal();
  const { data } = query;
  if (!data) return <PortalPending query={query} />;

  return (
    <section className="workdesk pm-desk am-desk" aria-labelledby="am-desk-title">
      <header className="workdesk-heading">
        <h2 id="am-desk-title">{t('Your account portfolio')}</h2>
      </header>
      <DashboardBody data={data} />
    </section>
  );
}

function DashboardBody({ data }: { data: ClientPortalData }) {
  const { t } = usePrefs();
  const { projects, today } = data;
  // FE-60: blocked = the status *category* (a renamed or extra blocked status counts too), with or without a
  // due date; overdue = open and past due, blocked ones included. Same rules as task-stats and Project Health.
  const tasks: ProjectTask[] = projects
    .flatMap((p) => (p.workItems ?? []).map((task) => ({ p, task })))
    .sort((a, b) => (a.task.dueDate ?? '9999').localeCompare(b.task.dueDate ?? '9999'));
  const blocked = tasks.filter(({ task }) => task.category === 'blocked');
  const overdue = tasks.filter(({ task }) => !task.done && task.dueDate && task.dueDate < today);
  // The counts come from the server (no 200-task limit); the lists only fill the rows.
  const total = (pick: (s: TaskStats) => number, fallback: number) =>
    projects.every((p) => p.taskStats) ? projects.reduce((n, p) => n + pick(p.taskStats!), 0) : fallback;
  const blockedCount = total((s) => s.blocked, blocked.length);
  const overdueCount = total((s) => s.overdue, overdue.length);

  const tiles = [
    { label: 'Total projects', value: projects.length, to: paths.amProjects },
    // FE-58: "active" is the project's own status, not whether a status report was published.
    { label: 'Active projects', value: projects.filter((p) => p.status === 'active').length, to: `${paths.amProjects}?status=active` },
    { label: 'Overdue tasks', value: overdueCount, to: paths.amOverdueTasks, tone: overdueCount ? 'late' : undefined },
    { label: 'Blocked tasks', value: blockedCount, to: paths.amBlockedTasks },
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
        <AttentionList blocked={blocked} overdue={overdue} blockedCount={blockedCount} overdueCount={overdueCount} />
        <NextActions projects={projects} today={today} />
        <section className="workdesk-list pm-desk-projects" aria-labelledby="am-desk-projects">
          <div className="workdesk-controls">
            <h3 id="am-desk-projects">{t('Projects at a glance')}</h3>
            <Link className="pm-desk-link" to={paths.amProjects}>{t('View all projects')}</Link>
          </div>
          {projects.slice(0, PROJECT_ROWS).map((p) => <ProjectRow key={p.id} p={p} today={today} />)}
          {!projects.length && <p className="pm-desk-note">{t('No projects yet')}</p>}
        </section>
      </div>
    </>
  );
}

type View = 'all' | 'overdue' | 'blocked';

/** Account Managers have no task page, so a row opens the task's project. */
function AttentionList({ blocked, overdue, blockedCount, overdueCount }: { blocked: ProjectTask[]; overdue: ProjectTask[]; blockedCount: number; overdueCount: number }) {
  const { t } = usePrefs();
  const [view, setView] = useState<View>('all');
  const rows = { all: [...blocked, ...overdue.filter(({ task }) => task.category !== 'blocked')], overdue, blocked }[view].slice(0, TASK_ROWS);

  return (
    <section className="workdesk-list" aria-labelledby="am-desk-attention">
      <div className="workdesk-controls">
        <h3 id="am-desk-attention">{t('Needs attention')}</h3>
        <FilterSelect label="Filter tasks" options={[['all', 'All tasks'], ['overdue', 'Overdue', overdueCount], ['blocked', 'Blocked', blockedCount]]} value={view} onChange={setView} />
      </div>
      {rows.length === 0 ? (
        <p className="pm-desk-note">{t('Nothing is blocked or overdue. Nice work.')}</p>
      ) : rows.map(({ p, task }) => (
        <article className="workdesk-card pm-desk-row" key={task.id}>
          <div className="workdesk-task-info">
            <Link className="workdesk-task" to={paths.amProject(p.id)}><strong>{task.title}</strong></Link>
            <div className="workdesk-task-meta"><span className="workdesk-key">{task.ref}</span><span>{p.name}</span></div>
          </div>
          <span className={`workdesk-status is-${task.category}`}><i aria-hidden="true" />{t(task.status)}</span>
          <span className="workdesk-priority">{task.assignee ?? t('Unassigned')}</span>
          <Due task={{ due_date: task.dueDate, status: { category: task.category ?? '' } }} />
          <span className="workdesk-open" aria-hidden="true"><Icon name="arrow" /></span>
        </article>
      ))}
      <footer className="workdesk-list-footer">
        {view !== 'blocked' && <Link className="pm-desk-link" to={paths.amOverdueTasks}>{t('All overdue tasks ({n})', { n: overdueCount })}</Link>}
        {view !== 'overdue' && <Link className="pm-desk-link" to={paths.amBlockedTasks}>{t('All blocked tasks ({n})', { n: blockedCount })}</Link>}
      </footer>
    </section>
  );
}

/** Change requests the client still has to answer, then the milestones that fall first. */
function NextActions({ projects, today }: { projects: ClientProject[]; today: string }) {
  const { t, lang } = usePrefs();
  const actions = [
    ...projects.flatMap((p) => p.changeRequests.filter((c) => c.status === 'waiting_for_client').map((c) => ({
      key: c.id, to: paths.amChangeRequest(p.id, c.id), title: c.title, note: [t('Waiting for client'), p.name],
    }))),
    ...upcomingMilestones(projects, today).all.map(({ p, m }) => ({
      key: m.id, to: paths.amMilestones(p.id), title: m.name, note: [t('Milestone'), p.name, t('Due {date}', { date: longDate(lang, m.dueDate) })],
    })),
  ].slice(0, ACTION_ROWS);

  return (
    <section className="workdesk-list pm-desk-next" aria-labelledby="am-desk-next">
      <h3 id="am-desk-next">{t('Your next actions')}</h3>
      <ul>
        {actions.map((a) => (
          <li className="panel-link" key={a.key}>
            <Link className="card-link-cover" to={a.to}>{a.title}</Link>
            <span>{a.note.join(' · ')}</span>
          </li>
        ))}
        {!actions.length && <li><span>{t('Nothing needs your action right now.')}</span></li>}
      </ul>
    </section>
  );
}

function ProjectRow({ p, today }: { p: ClientProject; today: string }) {
  const { t, lang } = usePrefs();
  const next = nextMilestone(p, today);
  const status = !p.status ? 'Planned' : p.status === 'active' ? 'Active' : STATUS_LABEL[p.status];
  return (
    <article className="workdesk-card pm-desk-row">
      <div className="workdesk-task-info">
        <Link className="workdesk-task" to={paths.amProject(p.id)}><strong>{p.name}</strong></Link>
        <div className="workdesk-task-meta">
          <span>{[t(p.internal ? 'Internal' : 'External'), p.organisation, t(status), next && t('Next milestone: {name}', { name: next.name })].filter(Boolean).join(' · ')}</span>
        </div>
      </div>
      <HealthChip health={p.health} />
      <TaskProgress p={p} />
      <span className="workdesk-muted">{p.dueDate ? t('Due {date}', { date: longDate(lang, p.dueDate) }) : t('Dates to be planned')}</span>
      <span className="workdesk-open" aria-hidden="true"><Icon name="arrow" /></span>
    </article>
  );
}
