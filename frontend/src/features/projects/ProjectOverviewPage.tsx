import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { PRIORITY_LABEL } from '@/features/accountManager/amWork';
import { useAuth } from '@/features/auth/AuthContext';
import { Icon } from '@/features/client/icons';
import { nextMilestone, useRoadmap } from '@/features/milestones/milestonesApi';
import { Due } from '@/features/tasks/MyWorkPage';
import { useMyTasks } from '@/features/tasks/myWorkApi';
import { BLOCKED_CATEGORIES, emptyFilter, useProjectMembers, useProjectTasks, type Task } from '@/features/tasks/tasksApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useTaskLink } from '@/features/tasks/taskLink';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { fmtDate } from '@/features/developer/devUi';
import { useProjectContext } from './ProjectLayout';
import { useTaskStats, type TaskStats } from './taskStatsApi';
import '@/features/tasks/myWork.css';
import './projectOverview.css';

const ROWS = 6;

/** Project Overview for PMs and developers, in the style of My Work: figures, the tasks to act on, then progress and dates. */
export function ProjectOverviewPage() {
  const { t } = usePrefs();
  const project = useProjectContext();
  const isPm = useAuth().user?.role === 'pm';
  const { data: stats, isPending, isError, refetch } = useTaskStats(project.id);

  if (isPending) return <LoadingState title="Loading overview" text="Fetching this project’s tasks." />;
  if (isError) return <ErrorState title="We couldn’t load the overview" text="Check your connection and try again." onRetry={() => void refetch()} />;

  const figures = [
    { label: 'Open tasks', value: stats.open, tone: '' },
    { label: 'Overdue', value: stats.overdue, tone: 'late' },
    { label: 'Blocked', value: stats.blocked, tone: 'blocked' },
    { label: 'Due this week', value: stats.due_this_week, tone: '' },
  ];
  return (
    <div className="dov">
      <dl className="workdesk-summary" aria-label={t('Work summary')}>
        {figures.map((f) => <div key={f.label}><dt>{t(f.label)}</dt><dd className={f.value ? f.tone : ''}>{f.value}</dd></div>)}
      </dl>
      <div className="dov-columns">
        <div className="dov-main">
          {isPm ? <TeamWork projectId={project.id} stats={stats} /> : <OwnWork projectId={project.id} blockedCount={stats.blocked} />}
          <Details />
        </div>
        <Progress stats={stats} />
      </div>
    </div>
  );
}

/** The developer's own open tasks here, or everything that is blocked in the project. */
function OwnWork({ projectId, blockedCount }: { projectId: string; blockedCount: number }) {
  const { t } = usePrefs();
  const [view, setView] = useState<'mine' | 'blocked'>('mine');
  const mine = useMyTasks();
  const blocked = useProjectTasks(projectId, { ...emptyFilter, category: 'blocked' }, { enabled: view === 'blocked' });
  const query = view === 'mine' ? mine : blocked;
  const own = mine.data?.items
    .filter((task) => task.project_id === projectId && task.status.category !== 'done')
    .sort((a, b) => (a.due_date ?? '9999').localeCompare(b.due_date ?? '9999'));
  const tasks = view === 'mine' ? own : blocked.data?.items;
  const total = view === 'mine' ? own?.length ?? 0 : blocked.data?.total ?? 0;
  const views = [['mine', 'Assigned to you', own?.length], ['blocked', 'Blocked', blockedCount]] as const;

  return (
    <WorkList projectId={projectId} views={views} view={view} onView={setView} query={query} tasks={tasks} total={total} showWho={view === 'blocked'}
      empty={<>
        <h3>{t(view === 'mine' ? 'No open tasks assigned to you here' : 'Nothing is blocked right now.')}</h3>
        {view === 'mine' && <p>{t('See the backlog for the rest of the project’s work.')}</p>}
      </>} />
  );
}

/** For the PM: everybody's open tasks here, soonest due date first, or only the overdue or blocked ones. */
function TeamWork({ projectId, stats }: { projectId: string; stats: TaskStats }) {
  const { t } = usePrefs();
  const [view, setView] = useState<'open' | 'overdue' | 'blocked'>('open');
  const query = useProjectTasks(projectId, emptyFilter);
  const open = query.data?.items.filter((task) => task.status.category !== 'done' && (view !== 'open' || task.status.category !== 'backlog'));
  const tasks = open?.filter((task) => view === 'open' || (view === 'blocked' ? task.status.category === 'blocked' : !!task.due_date && task.due_date < stats.today));
  const views = [['open', 'Open', undefined], ['overdue', 'Overdue', stats.overdue], ['blocked', 'Blocked', stats.blocked]] as const;
  return (
    <WorkList projectId={projectId} views={views} view={view} onView={setView} query={query} tasks={tasks} total={view === 'open' ? tasks?.length ?? 0 : stats[view]} showWho
      empty={<h3>{t({ open: 'No open tasks', overdue: 'Nothing is overdue', blocked: 'Nothing is blocked right now.' }[view])}</h3>} />
  );
}

interface WorkListProps<V extends string> {
  projectId: string;
  views: readonly (readonly [V, string, number | undefined])[];
  view: V;
  onView: (view: V) => void;
  query: { isPending: boolean; isError: boolean; refetch: () => unknown };
  tasks: Task[] | undefined;
  total: number;
  showWho: boolean;
  empty: ReactNode;
}

function WorkList<V extends string>({ projectId, views, view, onView, query, tasks, total, showWho, empty }: WorkListProps<V>) {
  const { t } = usePrefs();
  return (
    <section className="workdesk-list dov-work" aria-label={t('Tasks')}>
      <div className="workdesk-controls">
        <div className="workdesk-views" role="group" aria-label={t('Filter tasks')}>
          {views.map(([key, label, count]) => (
            <button key={key} type="button" aria-pressed={view === key} onClick={() => onView(key)}>{t(label)}{!!count && <span>{count}</span>}</button>
          ))}
        </div>
        <Link className="dov-link" to={paths.projectList(projectId)}>{t('View backlog')}</Link>
      </div>
      {query.isPending ? <p className="dov-note" role="status">{t('Loading…')}</p>
        : query.isError || !tasks ? <div className="workdesk-empty"><h3>{t('We couldn’t load the tasks')}</h3><p>{t('Check your connection and try again.')}</p><button type="button" onClick={() => void query.refetch()}>{t('Try again')}</button></div>
        : !tasks.length ? <div className="workdesk-empty">{empty}</div>
        : tasks.slice(0, ROWS).map((task) => <TaskRow key={task.id} task={task} showWho={showWho} />)}
      {!!tasks && total > ROWS && (
        <footer className="workdesk-list-footer"><span>{t('Showing {from}–{to} of {total} tasks', { from: 1, to: ROWS, total })}</span></footer>
      )}
    </section>
  );
}

function TaskRow({ task, showWho }: { task: Task; showWho: boolean }) {
  const { t } = usePrefs();
  const taskLink = useTaskLink();
  const reason = BLOCKED_CATEGORIES.find((c) => c.value === task.blocked_category)?.label;
  return (
    <article className="workdesk-card dov-row">
      <div className="workdesk-task-info">
        <Link className="workdesk-task" {...taskLink(task.id)}><strong>{task.title}</strong></Link>
        <div className="workdesk-task-meta">
          <span className="workdesk-key">{task.key}</span>
          {showWho && <span>{task.assignee?.name ?? t('Unassigned')}</span>}
          {showWho && reason && <span>{t(reason)}</span>}
        </div>
      </div>
      <span className={`workdesk-status is-${task.status.category}`}><i aria-hidden="true" />{t(task.status.name)}</span>
      <span className={`workdesk-priority is-${task.priority}`}>{t(PRIORITY_LABEL[task.priority])}</span>
      <Due task={task} />
      <span className="workdesk-open" aria-hidden="true"><Icon name="arrow" /></span>
    </article>
  );
}

function Progress({ stats }: { stats: TaskStats }) {
  const { t } = usePrefs();
  const percent = stats.overall_progress;
  return (
    <section className="dov-card" aria-labelledby="dov-progress">
      <div className="dov-card-head"><h2 id="dov-progress">{t('Overall progress')}</h2><strong>{percent == null ? '–' : `${percent}%`}</strong></div>
      <div className="dov-bar" role="progressbar" aria-labelledby="dov-progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent ?? undefined}><i style={{ width: `${percent ?? 0}%` }} /></div>
      <p>{stats.total ? t('{done} of {total} tasks complete', { done: stats.completed, total: stats.total }) : t('No progress to show yet')}</p>
      <Counts title="Tasks by status" rows={stats.by_status.map((s) => ({ key: s.status.id, label: s.status.name, count: s.count, tone: s.status.category }))} />
      <Counts title="Tasks by priority" rows={stats.by_priority.map((p) => ({ key: p.priority, label: PRIORITY_LABEL[p.priority], count: p.count, tone: '' }))} />
    </section>
  );
}

function Counts({ title, rows }: { title: string; rows: { key: string; label: string; count: number; tone: string }[] }) {
  const { t } = usePrefs();
  const max = Math.max(1, ...rows.map((r) => r.count));
  return (
    <div className="dov-counts">
      <h3>{t(title)}</h3>
      <dl>
        {rows.map((r) => (
          <div key={r.key} className={r.count ? undefined : 'is-zero'}>
            <dt>{t(r.label)}</dt>
            <dd><span className="dov-count-track" aria-hidden="true"><i className={`is-${r.tone}`} style={{ width: `${(r.count / max) * 100}%` }} /></span>{r.count}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function Details() {
  const { t } = usePrefs();
  const project = useProjectContext();
  const isPm = useAuth().user?.role === 'pm';
  const { data: members } = useProjectMembers(project.id);
  const next = nextMilestone(useRoadmap(project.id).data);
  return (
    <section className="dov-card" aria-labelledby="dov-details">
      <div className="dov-card-head">
        <h2 id="dov-details">{t('Project details')}</h2>
        {isPm && <Link className="dov-link" to={paths.projectMilestones(project.id)}>{t('View milestones')}</Link>}
      </div>
      <dl className="dov-details">
        {next && <div><dt>{t('Next milestone')}</dt><dd>{next.name}<small>{fmtDate(next.due_date)}</small></dd></div>}
        <div><dt>{t('Target end date')}</dt><dd>{project.target_end_date ? fmtDate(project.target_end_date) : t('Not set')}</dd></div>
        {project.client_organisation && <div><dt>{t('Client')}</dt><dd>{project.client_organisation.name}</dd></div>}
        <div><dt>{t('Team members')}</dt><dd>{members ? members.map((m) => m.name).join(', ') || '–' : '–'}</dd></div>
      </dl>
    </section>
  );
}
