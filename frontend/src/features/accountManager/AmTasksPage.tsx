import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ListPager, usePaged } from '@/features/admin/AdminUi';
import { useClientPortal } from '@/features/client/clientPortalApi';
import { Icon } from '@/features/client/icons';
import { PortalPending } from '@/features/client/ui';
import type { ClientProject } from '@/features/client/types';
import { Due } from '@/features/tasks/MyWorkPage';
import { PRIORITIES, PRIORITY_LABEL, statusNames } from './amWork';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/dashboard/pmList.css';
import './amDesk.css';

const NO_FILTERS = { q: '', project: '', status: '', priority: '', assignee: '' };
/** The assignee filter's value for tasks nobody has; no person is called this. */
const NOBODY = '-';

/** Task List: every task of the Account Manager's projects in the shared list card, open ones first, soonest due date on top. */
export function AmTasksPage() {
  const query = useClientPortal();
  if (!query.data) return <PortalPending query={query} />;
  return <TaskTable projects={query.data.projects} />;
}

function TaskTable({ projects }: { projects: ClientProject[] }) {
  const { t } = usePrefs();
  const [filters, setFilters] = useState(NO_FILTERS);
  const all = useMemo(
    () =>
      projects
        .flatMap((p) => (p.workItems ?? []).map((w) => ({ ...w, project: p.name, projectId: p.id })))
        .sort((a, b) => Number(a.done) - Number(b.done) || (a.dueDate ?? '9999').localeCompare(b.dueDate ?? '9999')),
    [projects],
  );
  const people = useMemo(() => [...new Set(all.flatMap((w) => w.assignee ?? []))].sort((a, b) => a.localeCompare(b)), [all]);
  const needle = filters.q.trim().toLowerCase();
  const found = all.filter(
    (w) =>
      (!filters.project || w.projectId === filters.project) &&
      (!filters.status || w.status === filters.status) &&
      (!filters.priority || w.priority === filters.priority) &&
      (!filters.assignee || (w.assignee ?? NOBODY) === filters.assignee) &&
      (!needle || `${w.ref} ${w.title} ${w.project}`.toLowerCase().includes(needle)),
  );
  const paged = usePaged(found);
  const change = (next: Partial<typeof NO_FILTERS>) => {
    setFilters((f) => ({ ...f, ...next }));
    paged.setPage(1);
  };

  const selects: { key: 'project' | 'status' | 'priority' | 'assignee'; label: string; all: string; options: [string, string][] }[] = [
    { key: 'project', label: 'Project', all: 'All projects', options: projects.map((p) => [p.id, p.name]) },
    { key: 'status', label: 'Status', all: 'All statuses', options: statusNames(all).map((s) => [s, t(s)]) },
    { key: 'priority', label: 'Priority', all: 'All priorities', options: PRIORITIES.map((p) => [p, t(PRIORITY_LABEL[p])]) },
    { key: 'assignee', label: 'Assignee', all: 'All assignees', options: [...people.map((n): [string, string] => [n, n]), [NOBODY, t('Unassigned')]] },
  ];

  return (
    <section className="workdesk pm-desk pm-list am-desk am-table" aria-labelledby="am-tasks-title">
      <header className="workdesk-heading">
        <h2 id="am-tasks-title">{t('All project tasks')}</h2>
      </header>
      <div className="workdesk-list">
        <div className="workdesk-controls">
          <div className="pm-list-tools">
            <label className="workdesk-search">
              <Icon name="search" />
              <input type="search" placeholder={t('Search tasks ...')} aria-label={t('Search tasks')} value={filters.q} onChange={(e) => change({ q: e.target.value })} />
            </label>
            {selects.map((s) => (
              <select key={s.key} aria-label={t(s.label)} value={filters[s.key]} onChange={(e) => change({ [s.key]: e.target.value })}>
                <option value="">{t(s.all)}</option>
                {s.options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            ))}
          </div>
        </div>
        {!found.length ? (
          <div className="workdesk-empty">
            <h3>{t(all.length ? 'No tasks match these filters.' : 'No tasks yet')}</h3>
            {all.length > 0 && <button type="button" onClick={() => change(NO_FILTERS)}>{t('Clear filters')}</button>}
          </div>
        ) : (
          <div className="pm-list-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t('Task')}</th>
                  <th scope="col">{t('Status')}</th>
                  <th scope="col">{t('Priority')}</th>
                  <th scope="col">{t('Assignee')}</th>
                  <th scope="col">{t('Due date')}</th>
                  <td />
                </tr>
              </thead>
              <tbody>
                {paged.shown.map((w) => (
                  <tr key={w.id}>
                    {/* Account Managers have no task page, so a row opens the task's project. */}
                    <th scope="row">
                      <Link to={paths.amProject(w.projectId)}>{w.title}</Link>
                      <small><code>{w.ref}</code>{w.project}</small>
                    </th>
                    <td><span className={`workdesk-status is-${w.category}`}><i aria-hidden="true" />{t(w.status)}</span></td>
                    <td><span className={`workdesk-priority is-${w.priority}`}>{t(PRIORITY_LABEL[w.priority])}</span></td>
                    <td>{w.assignee ?? t('Unassigned')}</td>
                    <td><Due task={{ due_date: w.dueDate, status: { category: w.category ?? '' } }} /></td>
                    <td className="go"><Icon name="arrow" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <ListPager paged={paged} label="Showing {from}–{to} of {total} tasks" />
      </div>
    </section>
  );
}
