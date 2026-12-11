import { useState } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useBlockedTasks, type BlockedCategory, type RoadmapType } from './portfolioHealthApi';
import { ProjectName } from './ProjectName';

const CATEGORIES: { value: BlockedCategory; label: string }[] = [
  { value: 'waiting_on_client', label: 'Waiting on client' },
  { value: 'no_resource', label: 'No resource' },
  { value: 'access_or_dependency', label: 'Access or dependency' },
  { value: 'other', label: 'Other' },
];
const LABEL = Object.fromEntries(CATEGORIES.map((c) => [c.value, c.label])) as Record<BlockedCategory, string>;
const DAY = 86_400_000;

/** Tasks in a blocked status across this tab's projects (GET /portfolio-health/blocked-tasks), longest blocked first. */
export function BlockedTasksSection({ type, today }: { type: RoadmapType; today: string }) {
  const { t } = usePrefs();
  const [category, setCategory] = useState<BlockedCategory | null>(null);
  const query = useBlockedTasks(type, category);
  const data = query.data;
  const all = data ? Object.values(data.by_category).reduce((n, c) => n + c, 0) : 0;
  const daysSince = (iso: string | null) => (iso ? Math.max(0, Math.floor((Date.parse(`${today}T23:59:59Z`) - Date.parse(iso)) / DAY)) : null);

  return (
    <section className="ph-card" aria-labelledby="ph-blocked-title">
      <h2 id="ph-blocked-title">{t('Blocked tasks')}</h2>
      <p className="ph-card-sub">{t('Tasks in a blocked status across these projects, longest blocked first.')}</p>

      {query.isError ? (
        <p className="ph-sub">
          {t('Could not load the blocked tasks.')}{' '}
          <button type="button" className="ph-edit" onClick={() => void query.refetch()}>{t('Try again')}</button>
        </p>
      ) : !data ? (
        <p className="ph-sub">{t('Loading…')}</p>
      ) : all === 0 ? (
        <p className="ph-sub">{t('No blocked tasks.')}</p>
      ) : (
        <>
          <div className="ph-cats" role="group" aria-label={t('Filter by category')}>
            <button type="button" className={category === null ? 'on' : undefined} aria-pressed={category === null} onClick={() => setCategory(null)}>
              {t('All')} <b>{all}</b>
            </button>
            {CATEGORIES.map((c) => (
              <button key={c.value} type="button" className={category === c.value ? 'on' : undefined} aria-pressed={category === c.value} onClick={() => setCategory(c.value)}>
                {t(c.label)} <b>{data.by_category[c.value] ?? 0}</b>
              </button>
            ))}
          </div>
          {data.items.length === 0 ? (
            <p className="ph-sub">{t('No blocked tasks in this category.')}</p>
          ) : (
            <div className="ph-table-wrap">
              <table className="ph-table">
                <thead>
                  <tr>
                    <th scope="col">{t('Task')}</th>
                    <th scope="col">{t('Project')}</th>
                    <th scope="col">{t('Category')}</th>
                    <th scope="col">{t('Reason')}</th>
                    <th scope="col">{t('Blocked for')}</th>
                    <th scope="col">{t('Assignee')}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((task) => {
                    const days = daysSince(task.blocked_at);
                    return (
                      <tr key={task.id}>
                        <td>
                          <span className="ph-key">{task.key}</span> {task.title}
                        </td>
                        <td><ProjectName id={task.project.id} name={task.project.name} /></td>
                        <td>{t(LABEL[task.blocked_category ?? 'other'])}</td>
                        <td className="ph-wrap">{task.blocked_reason || '–'}</td>
                        <td>{days === null ? '–' : t(days === 1 ? '{n} day' : '{n} days', { n: days })}</td>
                        <td>{task.assignee?.name ?? t('Unassigned')}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {data.total > data.items.length && (
            <p className="ph-sub">{t('Showing {a} of {b}', { a: data.items.length, b: data.total })}</p>
          )}
        </>
      )}
    </section>
  );
}
