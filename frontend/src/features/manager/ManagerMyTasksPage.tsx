import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { PriorityMark } from '@/features/accountManager/AmWorkParts';
import { fmtDate } from '@/features/developer/devUi';
import { useMyTasks } from '@/features/tasks/myWorkApi';
import { useTaskLink } from '@/features/tasks/taskLink';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import '@/features/accountManager/amWork.css';

/** My tasks for a Manager (switched on by the administrator): what is assigned to them across projects, from GET /me/tasks. */
export function ManagerMyTasksPage() {
  const { t } = usePrefs();
  const taskLink = useTaskLink();
  const tasks = useMyTasks();
  const [q, setQ] = useState('');
  const [projectId, setProjectId] = useState('');

  const all = tasks.data?.items ?? [];
  const projects = useMemo(() => [...new Map(all.map((x) => [x.project_id, x.project_name ?? x.project_id])).entries()], [all]);
  const rows = all.filter((x) => {
    const needle = q.trim().toLowerCase();
    return (!projectId || x.project_id === projectId) && (!needle || `${x.key} ${x.title} ${x.project_name ?? ''}`.toLowerCase().includes(needle));
  });

  if (tasks.isPending) return <LoadingState title={t('Loading your tasks')} text={t('Fetching the tasks assigned to you.')} />;
  if (tasks.isError) return <ErrorState title={t('We couldn’t load your tasks')} text={t('Check your connection and try again.')} onRetry={() => void tasks.refetch()} />;

  return (
    <div className="am-page wk">
      <h1>{t('My tasks')}</h1>
      <div className="wk-bar">
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Search tasks ...')} aria-label={t('Search tasks')} />
        <select value={projectId} onChange={(e) => setProjectId(e.target.value)} aria-label={t('Project')}>
          <option value="">{t('Project: All')}</option>
          {projects.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </div>
      <section className="card wk-card">
        <h3>{t('Assigned to me')} <small>{t('{n} tasks', { n: rows.length })}</small></h3>
        {rows.length === 0 ? (
          <EmptyState title={t('No tasks assigned')} text={t('Tasks assigned to you will appear here.')} />
        ) : (
          <table className="wk-table">
            <thead>
              <tr><th>{t('Task / Project')}</th><th>{t('Status')}</th><th>{t('Due date')}</th><th>{t('Priority')}</th></tr>
            </thead>
            <tbody>
              {rows.map((x) => (
                <tr key={x.id}>
                  <td><Link {...taskLink(x.id)} className="wk-title">{x.key} · {x.title} · {x.project_name}</Link></td>
                  <td>{x.status.name}</td>
                  <td className="muted">{x.due_date ? fmtDate(x.due_date) : '–'}</td>
                  <td><PriorityMark priority={x.priority} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
