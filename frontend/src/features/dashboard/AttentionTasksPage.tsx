import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { paddedDate } from '@/features/client/format';
import { Due } from '@/features/tasks/MyWorkPage';
import { PRIORITY_LABEL } from '@/features/tasks/TaskParts';
import { useTaskLink } from '@/features/tasks/taskLink';
import { FilterSelect } from '@/shared/ui/FilterSelect';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { CountedList } from './CountedList';
import { ATTENTION_PAGE_SIZE, useAttentionTasks, type AttentionKind } from './dashboardApi';
import '@/features/tasks/myWork.css';
import './dashboard.css';
import './dashboardTabs.css';
import './pmList.css';

const TEXT: Record<AttentionKind, { title: string; empty: string; note: string }> = {
  blocked: { title: 'Blocked tasks', empty: 'Nothing is blocked', note: 'Tasks in a blocked status, across your projects.' },
  overdue: { title: 'Overdue tasks', empty: 'Nothing is overdue', note: 'Open tasks past their due date, across your projects.' },
};

/** Every blocked or overdue task behind the card on the PM and Account Manager dashboards. */
export function AttentionTasksPage({ kind }: { kind: AttentionKind }) {
  return useAuth().user?.role === 'pm' ? <PmAttentionTasks kind={kind} /> : <AmAttentionTasks kind={kind} />;
}

const KINDS = [['overdue', 'Overdue'], ['blocked', 'Blocked']] as const;

/** The PM's list, in the style of their dashboard, with a dropdown to go to the other list. */
function PmAttentionTasks({ kind }: { kind: AttentionKind }) {
  const { t } = usePrefs();
  const taskLink = useTaskLink();
  const [page, setPage] = useState(1);
  const query = useAttentionTasks(kind, page);
  const other = useAttentionTasks(kind === 'overdue' ? 'blocked' : 'overdue', 1);
  const text = TEXT[kind];
  const navigate = useNavigate();
  const open = (next: AttentionKind) => {
    setPage(1);
    navigate(next === 'overdue' ? paths.overdueTasks : paths.blockedTasks);
  };

  if (query.isError) return <ErrorState title="We couldn’t load the tasks" text="Check your connection and try again." onRetry={() => void query.refetch()} />;
  if (!query.data) return <LoadingState title="Loading tasks" />;

  const { items, total } = query.data;
  const pages = Math.max(1, Math.ceil(total / ATTENTION_PAGE_SIZE));

  return (
    <section className="page-body pm-desk pm-list" aria-labelledby="pm-attention-title">
      <Link className="pm-desk-link pm-list-back" to={paths.dashboard}>← {t('Back to Dashboard')}</Link>
      <div className="workdesk-heading">
        <div>
          <h2 id="pm-attention-title">{t(text.title)}</h2>
          <p>{t(text.note)}</p>
        </div>
      </div>
      <div className="workdesk-list">
        <div className="workdesk-controls">
          <FilterSelect label="Filter tasks" options={KINDS.map(([key, label]) => [key, label, key === kind ? total : other.data?.total] as const)} value={kind} onChange={open} />
        </div>
        {items.length === 0 ? (
          <div className="workdesk-empty"><h3>{t(text.empty)}</h3></div>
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
                </tr>
              </thead>
              <tbody>
                {items.map((task) => (
                  <tr key={task.id}>
                    <th scope="row">
                      <Link {...taskLink(task.id)}>{task.title}</Link>
                      <small><code>{task.key}</code><Link className="pm-list-sub" to={paths.project(task.project_id)}>{task.project_name}</Link></small>
                    </th>
                    <td><span className={`workdesk-status is-${task.status.category}`}><i aria-hidden="true" />{t(task.status.name)}</span></td>
                    <td>{t(PRIORITY_LABEL[task.priority])}</td>
                    <td>{task.assignee?.name ?? t('Unassigned')}</td>
                    <td><Due task={task} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 && (
          <div className="workdesk-list-footer">
            <span>{t('Page {n} of {total}', { n: page, total: pages })}</span>
            <nav aria-label={t('Pagination')}>
              <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('Previous')}</button>
              <button type="button" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t('Next')}</button>
            </nav>
          </div>
        )}
      </div>
    </section>
  );
}

/** The Account Manager's list: they have no task page, so their rows open the project. */
function AmAttentionTasks({ kind }: { kind: AttentionKind }) {
  const { t, lang } = usePrefs();
  const [page, setPage] = useState(1);
  const query = useAttentionTasks(kind, page);
  const text = TEXT[kind];

  if (query.isError) return <ErrorState title="We couldn’t load the tasks" text="Check your connection and try again." onRetry={() => void query.refetch()} />;
  if (!query.data) return <LoadingState title="Loading tasks" />;

  const { items, total } = query.data;
  const pages = Math.max(1, Math.ceil(total / ATTENTION_PAGE_SIZE));
  const project = paths.amProject;

  return (
    <CountedList
      back={paths.amHome}
      title={text.title}
      note={t(text.note)}
      count={total}
      empty={text.empty}
      columns={['Task', 'Project', 'Assignee', 'Status', 'Due date']}
      rows={items.map((task) => ({
        key: task.id,
        cells: [
          <Link className="ph-name" to={project(task.project_id)}>{task.key} · {task.title}</Link>,
          <Link to={project(task.project_id)}>{task.project_name}</Link>,
          task.assignee?.name ?? t('Unassigned'),
          t(task.status.name),
          paddedDate(lang, task.due_date),
        ],
      }))}
      footer={pages > 1 && (
        <div className="ph-pages">
          <button type="button" className="btn secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('Previous')}</button>
          <span>{t('Page {n} of {total}', { n: page, total: pages })}</span>
          <button type="button" className="btn secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t('Next')}</button>
        </div>
      )}
    />
  );
}
