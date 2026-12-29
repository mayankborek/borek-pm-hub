import { useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { addDaysIso, daysOverdue, todayIso } from '@/features/projects/projectUi';
import { fmtDate } from '@/features/developer/devUi';
import { PRIORITY_LABEL } from '@/features/accountManager/amWork';
import { Icon } from '@/features/client/icons';
import { FilterSelect } from '@/shared/ui/FilterSelect';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useTaskLink } from '@/features/tasks/taskLink';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useMyTasks } from './myWorkApi';
import type { Task } from './tasksApi';
import './myWork.css';

type View = 'open' | 'blocked' | 'done' | 'all';
const PAGE_SIZE = 20;
const PRIORITY_ORDER = { highest: 0, high: 1, medium: 2, low: 3, lowest: 4 };
type Dated = Pick<Task, 'due_date'> & { status: { category: string } };
const isOpen = (task: Pick<Dated, 'status'>) => task.status.category !== 'done';
const byDue = (a: Task, b: Task) => (a.due_date ?? '9999-12-31').localeCompare(b.due_date ?? '9999-12-31') || PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || a.key.localeCompare(b.key);

/** Assigned work with summary tiles and compact task rows. */
export function MyWorkPage() {
  const { t } = usePrefs();
  const query = useMyTasks();
  return (
    <section className="workdesk" aria-labelledby="workdesk-title">
      <header className="workdesk-heading">
        <div><h2 id="workdesk-title">{t('Assigned to you')}</h2></div>
        <Link className="workdesk-projects" to={paths.projects}>{t('View projects')} <span aria-hidden="true">↗</span></Link>
      </header>
      {query.isPending ? <LoadingState title={t('Loading your work')} text={t('Fetching your assigned tasks and items that need attention.')} />
        : query.isError ? <ErrorState title={t('We couldn’t load your work')} text={t('Check your connection and try again.')} onRetry={() => void query.refetch()} />
        : <WorkList tasks={query.data.items} />}
    </section>
  );
}

function WorkList({ tasks }: { tasks: Task[] }) {
  const { t } = usePrefs();
  const taskLink = useTaskLink();
  const [view, setView] = useState<View>('open');
  const [search, setSearch] = useState('');
  const [project, setProject] = useState('');
  const [sort, setSort] = useState('due');
  const [page, setPage] = useState(1);
  const today = todayIso();
  const open = tasks.filter(isOpen);
  const blocked = open.filter((task) => task.status.category === 'blocked');
  const overdue = open.filter((task) => task.due_date && task.due_date < today);
  const thisWeek = open.filter((task) => task.due_date && task.due_date >= today && task.due_date <= addDaysIso(7));
  const counts = { open: open.length, blocked: blocked.length, done: tasks.length - open.length, all: tasks.length };
  const projects = [...new Map(tasks.map((task) => [task.project_id, task.project_name])).entries()].sort((a, b) => a[1].localeCompare(b[1]));
  const needle = search.trim().toLocaleLowerCase();
  const filtered = tasks.filter((task) => (view === 'all' || (view === 'open' ? isOpen(task) : task.status.category === view))
    && (!project || task.project_id === project)
    && (!needle || `${task.key} ${task.title} ${task.project_name} ${task.status.name}`.toLocaleLowerCase().includes(needle)))
    .sort(sort === 'priority' ? (a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || byDue(a, b) : byDue);
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const current = Math.min(page, pages);
  const shown = filtered.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);
  const updateView = (value: View) => { setView(value); setPage(1); };
  const clear = () => { setSearch(''); setProject(''); setPage(1); };
  if (!tasks.length) return <EmptyState title={t('No tasks assigned')} text={t('Tasks assigned to you will appear here. Ask your Project Manager if you expected some.')} />;
  return (
    <>
      <dl className="workdesk-summary" aria-label={t('Work summary')}>
        {[['Open tasks', open.length, ''], ['Overdue', overdue.length, overdue.length ? 'late' : ''], ['Blocked', blocked.length, blocked.length ? 'blocked' : ''], ['Due in the next 7 days', thisWeek.length, '']].map(([label, value, tone]) => (
          <div key={label}><dt>{t(String(label))}</dt><dd className={String(tone)}>{value}</dd></div>
        ))}
      </dl>
      <div className="workdesk-list">
        <div className="workdesk-controls">
          <div className="workdesk-filters">
            <label className="workdesk-search"><Icon name="search" /><input type="search" aria-label={t('Search tasks')} placeholder={t('Search tasks')} value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} /></label>
            <FilterSelect label="Filter tasks" options={[['open', 'Open', counts.open], ['blocked', 'Blocked', counts.blocked], ['done', 'Done', counts.done], ['all', 'All tasks', counts.all]]} value={view} onChange={updateView} />
            <details className="workdesk-more-filters"><summary>{t('Filters')}{project && <span aria-label={t('Filter by project')}> · 1</span>}</summary><div className="workdesk-filter-panel"><select aria-label={t('Filter by project')} value={project} onChange={(event) => { setProject(event.target.value); setPage(1); }}><option value="">{t('All projects')}</option>{projects.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select>
            <select aria-label={t('Sort tasks')} value={sort} onChange={(event) => { setSort(event.target.value); setPage(1); }}><option value="due">{t('Due date')}</option><option value="priority">{t('Priority')}</option></select></div></details>
          </div>
        </div>
        {!shown.length ? <div className="workdesk-empty"><h3>{t('No tasks in this view')}</h3><p>{t('Try another view or clear your filters.')}</p>{(search || project) && <button type="button" onClick={clear}>{t('Clear filters')}</button>}</div> : (
          <div className="workdesk-cards" aria-label={t('Assigned tasks')}>
            {shown.map((task) => <article className={`workdesk-card is-${task.status.category}`} key={task.id} title={t(PRIORITY_LABEL[task.priority])}>
              <div className="workdesk-task-info"><Link className="workdesk-task" {...taskLink(task.id)}><strong>{task.title}</strong></Link><div className="workdesk-task-meta"><span className="workdesk-key">{task.key}</span><Link className="workdesk-project" to={paths.project(task.project_id)}>{task.project_name}</Link></div></div>
              <span className={`workdesk-status is-${task.status.category}`}><i aria-hidden="true" />{t(task.status.name)}</span>
              <span className={`workdesk-priority is-${task.priority}`}>{t(PRIORITY_LABEL[task.priority])}</span>
              <Due task={task} />
              <Link className="workdesk-open" {...taskLink(task.id)} aria-label={t('Open {title}', { title: task.title })}><Icon name="arrow" /></Link>
            </article>)}
          </div>
        )}
        <footer className="workdesk-list-footer">
          <span aria-live="polite">{t('Showing {from}–{to} of {total} tasks', { from: filtered.length ? (current - 1) * PAGE_SIZE + 1 : 0, to: Math.min(current * PAGE_SIZE, filtered.length), total: filtered.length })}</span>
          {pages > 1 && <nav aria-label={t('Pagination')}><button type="button" disabled={current === 1} onClick={() => setPage(current - 1)}>{t('Previous')}</button><span>{current} / {pages}</span><button type="button" disabled={current === pages} onClick={() => setPage(current + 1)}>{t('Next')}</button></nav>}
        </footer>
      </div>
    </>
  );
}

export function Due({ task }: { task: Dated }) {
  const { t } = usePrefs();
  if (!task.due_date) return <span className="workdesk-muted">{t('No due date')}</span>;
  const late = isOpen(task) ? daysOverdue(task.due_date, todayIso()) : 0;
  const label = late ? t(late === 1 ? '1 day overdue' : '{n} days overdue', { n: late })
    : task.due_date === todayIso() && isOpen(task) ? t('Due today') : fmtDate(task.due_date);
  return <time className={late ? 'workdesk-due is-late' : 'workdesk-due'} dateTime={task.due_date} title={fmtDate(task.due_date)}>{label}</time>;
}
