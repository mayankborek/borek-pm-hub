import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQueries } from '@tanstack/react-query';
import { paths } from '@/app/routes';
import { api } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill } from '@/shared/ui/Pill';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useAuth } from '@/features/auth/AuthContext';
import type { CrStatus } from '@/features/client/changeRequestsApi';
import { useProjects } from '@/features/projects/projectsApi';
import { STATUS } from './ProjectChangeRequestsPage';
import type { StaffCr, StaffCrList } from './changeRequestsStaffApi';
import '@/features/accountManager/am.css';
import '@/features/portfolioHealth/portfolioHealth.css';

const FILTERS: (CrStatus | 'all')[] = ['all', 'pending', 'in_review', 'approved', 'declined'];
const day = (stamp: string | null) => (stamp ? stamp.slice(0, 10) : '–');

interface Row extends StaffCr {
  projectName: string;
  projectCode: string;
}

/**
 * Read-only roll-up of every change request across the projects the signed-in Manager or Account Manager
 * can see. It reads the same per-project endpoint the project tabs use (same query key), so nothing is
 * copied and each row shows the latest status.
 */
export function AllChangeRequestsPage() {
  const { t } = usePrefs();
  const { user } = useAuth();
  const projects = useProjects();
  const [filter, setFilter] = useState<CrStatus | 'all'>('all');
  const [q, setQ] = useState('');

  const items = projects.data?.items ?? [];
  const lists = useQueries({
    queries: items.map((p) => ({
      queryKey: ['staff-cr', p.id],
      queryFn: () => api<StaffCrList>(`/projects/${p.id}/change-requests`),
      refetchInterval: 30_000,
    })),
  });

  const rows = useMemo<Row[]>(
    () =>
      lists
        .flatMap((l, i) => (l.data?.items ?? []).map((cr) => ({ ...cr, projectName: items[i].name, projectCode: items[i].code })))
        .sort((a, b) => b.created_at.localeCompare(a.created_at)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [lists.map((l) => l.dataUpdatedAt).join(), items],
  );

  if (!user) return null;
  if (projects.isError) return <ErrorState title="We couldn’t load the change requests" onRetry={() => void projects.refetch()} />;
  if (!projects.data || (items.length > 0 && lists.every((l) => l.isPending))) return <LoadingState title="Loading change requests" />;

  const failed = lists.filter((l) => l.isError).length;
  const needle = q.trim().toLowerCase();
  const matches = rows.filter(
    (r) => !needle || [r.code, r.title, r.projectName, r.projectCode].some((s) => s.toLowerCase().includes(needle)),
  );
  const count = (f: CrStatus | 'all') => matches.filter((r) => f === 'all' || r.status === f).length;
  const shown = matches.filter((r) => filter === 'all' || r.status === filter);

  const requestPath = (r: Row) =>
    user.role === 'manager' ? paths.managerChangeRequest(r.project_id, r.id) : paths.amChangeRequest(r.project_id, r.id);

  return (
    <div className="ph">
      <section className="ph-card" aria-label={t('Change Requests')}>
        <h3>
          {t('Change Requests')} <small>{t('{n} requests in total', { n: rows.length })}</small>
        </h3>

        <div className="ph-bar">
          <div className="ph-tabs" role="tablist" aria-label={t('Filter by status')}>
            {FILTERS.map((f) => (
              <button key={f} type="button" role="tab" aria-selected={filter === f} className={filter === f ? 'on' : undefined} onClick={() => setFilter(f)}>
                {t(f === 'all' ? 'All' : STATUS[f].label)} <span>{count(f)}</span>
              </button>
            ))}
          </div>
          <input
            type="search"
            className="input ph-search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t('Search by code, title or project')}
            aria-label={t('Search by code, title or project')}
          />
        </div>

        {failed > 0 && <p className="small ph-sub" role="alert" style={{ padding: '0 20px 16px' }}>{t('Some projects could not be loaded.')}</p>}

        {shown.length === 0 ? (
          <EmptyState
            title={rows.length === 0 ? 'No change requests yet' : 'Nothing with this status'}
            text={rows.length === 0 ? undefined : 'Choose another status to see more.'}
          />
        ) : (
          <div className="ph-scroll">
          <table className="ph-table">
            <thead>
              <tr>
                <th>{t('Request')}</th>
                <th>{t('Project')}</th>
                <th>{t('Status')}</th>
                <th>{t('Submitted by')}</th>
                <th>{t('Submitted')}</th>
                <th>{t('Decided')}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.id}>
                  <td>
                    <Link className="ph-name" to={requestPath(r)}>{r.code} · {r.title}</Link>
                  </td>
                  <td>{r.projectCode} · {r.projectName}</td>
                  <td><Pill tone={STATUS[r.status].tone}>{STATUS[r.status].label}</Pill></td>
                  <td>{r.submitted_by.name}</td>
                  <td>{day(r.created_at)}</td>
                  <td>{day(r.decided_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        )}
      </section>
    </div>
  );
}
