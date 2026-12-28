import { useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { paddedDate } from '@/features/client/format';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { CountedList } from './CountedList';
import { ATTENTION_PAGE_SIZE, useAttentionTasks, type AttentionKind } from './dashboardApi';

const TEXT: Record<AttentionKind, { title: string; empty: string; note: string }> = {
  blocked: { title: 'Blocked tasks', empty: 'Nothing is blocked', note: 'Tasks in a blocked status, across your projects.' },
  overdue: { title: 'Overdue tasks', empty: 'Nothing is overdue', note: 'Open tasks past their due date, across your projects.' },
};

/** Every blocked or overdue task behind the card on the PM and Account Manager dashboards. */
export function AttentionTasksPage({ kind }: { kind: AttentionKind }) {
  const { t, lang } = usePrefs();
  const am = useAuth().user?.role === 'account_manager';
  const [page, setPage] = useState(1);
  const query = useAttentionTasks(kind, page);
  const text = TEXT[kind];

  if (query.isError) return <ErrorState title="We couldn’t load the tasks" text="Check your connection and try again." onRetry={() => void query.refetch()} />;
  if (!query.data) return <LoadingState title="Loading tasks" />;

  const { items, total } = query.data;
  const pages = Math.max(1, Math.ceil(total / ATTENTION_PAGE_SIZE));
  const project = am ? paths.amProject : paths.project;

  return (
    <CountedList
      back={am ? paths.amHome : paths.dashboard}
      title={text.title}
      note={t(text.note)}
      count={total}
      empty={text.empty}
      columns={['Task', 'Project', 'Assignee', 'Status', 'Due date']}
      rows={items.map((task) => ({
        key: task.id,
        cells: [
          // Account Managers have no task page: their rows open the project.
          <Link className="ph-name" to={am ? project(task.project_id) : paths.task(task.id)}>{task.key} · {task.title}</Link>,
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
