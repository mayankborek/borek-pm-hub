import { useMemo, useState } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { paddedDate, shortDate } from '@/features/client/format';
import { EmptyCard } from '@/features/client/ui';
import type { WorkItem } from '@/features/client/types';
import { FilterMenu } from '@/features/tasks/TaskParts';
import { emptyFilter, type StatusCategory, type TaskFilter } from '@/features/tasks/tasksApi';
import { CR_LABEL } from '@/features/client/labels';
import { PRIORITY_ICON, PRIORITY_LABEL, avatarColor, initialsOf, statusNames } from './amWork';
import '@/features/projects/projects.css';
import '@/features/projects/backlog.css';
import '@/features/projects/board.css';
import './amWork.css';

const PER_PAGE = 10;
/** Same rule as the PM Board: named workflow states keep their heading colour, other statuses use their category colour. */
const NAME_TONE: Record<string, string> = { 'code review': 'review', testing: 'testing' };
const tone = (name: string, category = 'todo') => NAME_TONE[name.toLowerCase()] ?? category;
const slug = (name: string) => name.toLowerCase().replace(/\s+/g, '-');

/** Search plus the PM Filter menu (Priority, Status) over a project's tasks; the status "id" is its name. */
function useWorkFilter(items: WorkItem[]) {
  const { t } = usePrefs();
  const [filter, setFilter] = useState<TaskFilter>(emptyFilter);
  const needle = filter.q.trim().toLowerCase();
  const shown = useMemo(
    () =>
      items.filter(
        (w) =>
          `${w.ref} ${w.title}`.toLowerCase().includes(needle) &&
          (!filter.priority || w.priority === filter.priority) &&
          (!filter.statusId || w.status === filter.statusId),
      ),
    [items, needle, filter.priority, filter.statusId],
  );
  const statuses = useMemo(
    () => statusNames(items).map((name) => ({ id: name, name, category: (items.find((w) => w.status === name)?.category ?? 'todo') as StatusCategory })),
    [items],
  );
  const bar = (
    <div className="task-filters" role="search">
      <input type="search" className="input search" value={filter.q} onChange={(e) => setFilter({ ...filter, q: e.target.value })} placeholder={t('Search tasks')} aria-label={t('Search tasks')} />
      <FilterMenu filter={filter} onChange={setFilter} onClear={() => setFilter(emptyFilter)} statuses={statuses} />
    </div>
  );
  return { shown, bar, filtered: needle !== '' || !!filter.priority || !!filter.statusId };
}

/** Open tasks of the current project that match the search box and filters. */
function useOpenTasks() {
  const { project } = useProjectContext();
  const items = useMemo(() => (project.workItems ?? []).filter((w) => !w.done), [project]);
  const { shown, bar, filtered } = useWorkFilter(items);
  return { open: shown, search: bar, searching: filtered };
}

const Face = ({ name }: { name: string | null }) => {
  const { t } = usePrefs();
  return name ? (
    <span className="avatar round" title={name} style={{ background: avatarColor(name) }} aria-hidden="true">{initialsOf(name)}</span>
  ) : (
    <span className="avatar round unassigned" title={t('Unassigned')} aria-label={t('Unassigned')}>?</span>
  );
};

/** Backlog tab, laid out like the PM Backlog: the project's open tasks as a sheet (Task, Status, Due date, Priority, Assignee). */
export function AmBacklogPage() {
  const { t, lang } = usePrefs();
  const { open, search, searching } = useOpenTasks();
  const [page, setPage] = useState(1);
  const pages = Math.max(1, Math.ceil(open.length / PER_PAGE));
  const current = Math.min(page, pages);
  const shown = open.slice((current - 1) * PER_PAGE, current * PER_PAGE);
  const from = open.length ? (current - 1) * PER_PAGE + 1 : 0;
  return (
    <div className="task-list-page bl2" style={{ marginTop: 20 }}>
      {search}
      <section className="sheet backlog" aria-label={t('Backlog')}>
        <h2>{t('Backlog')}</h2>
        <div className="scroll">
          <table aria-label={t('Backlog')}>
            <colgroup><col /><col className="c-status" /><col className="c-due" /><col className="c-pri" /><col className="c-who" /></colgroup>
            <thead>
              <tr>
                <th scope="col">{t('Task')}</th>
                <th scope="col">{t('Status')}</th>
                <th scope="col">{t('Due date')}</th>
                <th scope="col">{t('Priority')}</th>
                <th scope="col">{t('Assignee')}</th>
              </tr>
            </thead>
            <tbody>
              {shown.length === 0 && (
                <tr className="empty"><td colSpan={5}>{t(searching ? 'No matching tasks. Try another search.' : 'No open tasks.')}</td></tr>
              )}
              {shown.map((w) => (
                <tr key={w.id}>
                  <th scope="row">{w.ref} · {w.title}</th>
                  <td className={`st-${slug(w.status)}`}>{t(w.status)}</td>
                  <td>{w.dueDate ? <time dateTime={w.dueDate}>{paddedDate(lang, w.dueDate)}</time> : '—'}</td>
                  <td className={`pr-${w.priority}`}><span className="pri"><img src={PRIORITY_ICON[w.priority]} alt="" width={16} height={16} />{t(PRIORITY_LABEL[w.priority])}</span></td>
                  <td>{w.assignee ? <span className="who"><Face name={w.assignee} />{w.assignee}</span> : t('Unassigned')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="pager">
          <p>{t('Showing {from}–{to} of {total} tasks · {n} per page', { from, to: Math.min(open.length, current * PER_PAGE), total: open.length, n: PER_PAGE })}</p>
          <nav aria-label={t('Pagination')}>
            <button type="button" disabled={current <= 1} onClick={() => setPage(current - 1)}>{t('Previous')}</button>
            {Array.from({ length: pages }, (_, i) => i + 1).map((n) => (
              <button key={n} type="button" aria-current={n === current ? 'page' : undefined} onClick={() => setPage(n)}>{n}</button>
            ))}
            <button type="button" disabled={current >= pages} onClick={() => setPage(current + 1)}>{t('Next')}</button>
          </nav>
        </div>
      </section>
    </div>
  );
}

/**
 * A read-only board laid out like the PM Board: planned work (not the backlog) in one column per status.
 * Used by the Manager's Board tab (Mayank, 11.12.2026); Account Managers no longer have a Board.
 */
export function ReadOnlyBoard({ items: all }: { items: WorkItem[] }) {
  const { t, lang } = usePrefs();
  const planned = useMemo(() => all.filter((w) => w.category !== 'backlog'), [all]);
  const { shown: items, bar, filtered: needle } = useWorkFilter(planned);
  const columns = statusNames(items);
  const category = (s: string) => items.find((w) => w.status === s)?.category;
  return (
    <>
      {bar}
      {columns.length === 0 ? (
        <EmptyCard title={needle ? 'No matching tasks' : 'No tasks on the board'} text={needle ? 'Try changing or clearing the filters.' : 'Tasks that are planned for this project will appear here.'} />
      ) : (
        <div className="kanban" aria-label={t('Board')}>
          {columns.map((s) => (
            <section key={s} className={`kcol tone-${tone(s, category(s))}`} aria-label={t(s)}>
              <div className="kcol-bar"><h3 className="kcol-head">{t(s)}</h3></div>
              <ul className="kcol-list">
                {items.filter((w) => w.status === s).map((w) => (
                  <li key={w.id}>
                    <article className="kcard" aria-label={`${w.ref} · ${w.title}`}>
                      <span className="kcard-top">
                        <span className="kchip"><i />{t(s)}</span>
                        <img src={PRIORITY_ICON[w.priority]} alt={t(PRIORITY_LABEL[w.priority])} title={t(PRIORITY_LABEL[w.priority])} width={16} height={16} />
                      </span>
                      <span className="kcard-title">{w.title}</span>
                      <span className="kcard-foot">
                        <Face name={w.assignee} />
                        <span className="kcard-due">{w.dueDate ? t('Due {date}', { date: shortDate(lang, w.dueDate) }) : t('No due date')}</span>
                      </span>
                    </article>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </>
  );
}

/** Change Requests tab: the project's requests and where each stands. */
export function AmChangeRequestsPage() {
  const { project } = useProjectContext();
  const { t } = usePrefs();
  const rows = project.changeRequests;
  return (
    <div className="wk">
      <section className="card wk-card">
        <h3>{t('Change Requests')} <small>{t('{n} requests in total', { n: rows.length })}</small></h3>
        {rows.length === 0 ? (
          <p className="small wk-empty">{t('No change requests yet.')}</p>
        ) : (
          <table className="wk-table">
            <thead><tr><th>{t('Request')}</th><th>{t('Status')}</th></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.ref}><td className="wk-title">{c.ref} · {c.title}</td><td>{t(CR_LABEL[c.status])}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
