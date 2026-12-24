import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useUrlFilter } from '@/shared/useUrlFilter';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill } from '@/shared/ui/Pill';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useAuth } from '@/features/auth/AuthContext';
import type { CrStatus } from '@/features/client/changeRequestsApi';
import { STATUS } from './ProjectChangeRequestsPage';
import { useAllChangeRequests, type CrSize, type PortfolioCr } from './changeRequestsStaffApi';
import '@/features/accountManager/am.css';
import '@/features/portfolioHealth/portfolioHealth.css';

const STATUSES: CrStatus[] = ['pending', 'in_review', 'approved', 'declined'];
const FILTERS: (CrStatus | 'all')[] = ['all', ...STATUSES];
const SIZES: CrSize[] = ['major', 'medium', 'minor'];
const SIZE_LABEL: Record<CrSize, string> = { major: 'Major', medium: 'Medium', minor: 'Minor' };
const PAGE_SIZE = 50;
const day = (stamp: string | null) => (stamp ? stamp.slice(0, 10) : '–');

/**
 * Read-only roll-up of every change request the signed-in Manager, Account Manager or PM (the projects they lead) can see. One call to
 * GET /change-requests: the server applies the access rules, the filters and the paging, and sends the
 * per-status counts and the number still waiting (those two ignore the filters).
 */
export function AllChangeRequestsPage() {
  const { t } = usePrefs();
  const { user } = useAuth();
  // In the URL (?status=in_review), so a dashboard card can open the list already filtered.
  const [status, setStatus] = useUrlFilter('status', STATUSES);
  const filter = status || 'all';
  const [size, setSize] = useState<CrSize | ''>('');
  const [q, setQ] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);

  // Wait for a pause in typing before asking the server.
  useEffect(() => {
    const id = setTimeout(() => {
      setSearch(q.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(id);
  }, [q]);

  const list = useAllChangeRequests({ status: status || undefined, size: size || undefined, q: search, page, page_size: PAGE_SIZE });

  if (!user) return null;
  if (list.isError) return <ErrorState title="We couldn’t load the change requests" onRetry={() => void list.refetch()} />;
  if (!list.data) return <LoadingState title="Loading change requests" />;

  const { items: shown, total, counts, waiting } = list.data;
  const everything = counts.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const filtered = filter !== 'all' || size !== '' || search !== '';

  const openRequest = user.role === 'manager' ? paths.managerChangeRequest : user.role === 'pm' ? paths.projectChangeRequest : paths.amChangeRequest;
  const requestPath = (r: PortfolioCr) => openRequest(r.project.id, r.id);

  return (
    <div className="ph">
      <section className="ph-card" aria-label={t('Change Requests')}>
        <h3>
          {t('Change Requests')} <small>{t('{n} requests in total', { n: everything })} · {t('{n} waiting', { n: waiting })}</small>
        </h3>

        <div className="ph-bar">
          <div className="ph-tabs" role="tablist" aria-label={t('Filter by status')}>
            {FILTERS.map((f) => (
              <button key={f} type="button" role="tab" aria-selected={filter === f} className={filter === f ? 'on' : undefined} onClick={() => { setStatus(f === 'all' ? '' : f); setPage(1); }}>
                {t(f === 'all' ? 'All' : STATUS[f].label)} <span>{f === 'all' ? everything : counts[f] ?? 0}</span>
              </button>
            ))}
          </div>
          <select className="input" value={size} aria-label={t('Filter by size')} onChange={(e) => { setSize(e.target.value as CrSize | ''); setPage(1); }}>
            <option value="">{t('All sizes')}</option>
            {SIZES.map((z) => <option key={z} value={z}>{t(SIZE_LABEL[z])}</option>)}
          </select>
          <input
            type="search"
            className="input ph-search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t('Search by code, title or project')}
            aria-label={t('Search by code, title or project')}
          />
        </div>

        {shown.length === 0 ? (
          <EmptyState
            title={filtered ? 'No change requests match' : 'No change requests yet'}
            text={filtered ? 'Change the filters to see more.' : undefined}
          />
        ) : (
          <div className="ph-scroll">
          <table className="ph-table">
            <thead>
              <tr>
                <th>{t('Request')}</th>
                <th>{t('Project')}</th>
                <th>{t('Size')}</th>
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
                  <td>{r.project.code} · {r.project.name}</td>
                  <td>{r.size ? t(SIZE_LABEL[r.size]) : '–'}</td>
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

        {pages > 1 && (
          <div className="ph-bar">
            <button type="button" className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('Previous')}</button>
            <span className="small">{t('Page {n} of {total}', { n: page, total: pages })}</span>
            <button type="button" className="btn" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t('Next')}</button>
          </div>
        )}
      </section>
    </div>
  );
}
