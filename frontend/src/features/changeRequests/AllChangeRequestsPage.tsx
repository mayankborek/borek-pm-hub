import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useUrlFilter } from '@/shared/useUrlFilter';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill } from '@/shared/ui/Pill';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useAuth } from '@/features/auth/AuthContext';
import type { CrStatus } from '@/features/client/changeRequestsApi';
import { SIZE_LABEL } from './ClientProjectRequest';
import { STATUS } from './ProjectChangeRequestsPage';
import { useAllChangeRequests, type CrSize, type PortfolioCr } from './changeRequestsStaffApi';
import { formatDate } from '@/features/projects/projectUi';
import '@/features/accountManager/am.css';
import '@/features/portfolioHealth/portfolioHealth.css';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/dashboard/pmList.css';

const STATUSES: CrStatus[] = ['pending', 'in_review', 'waiting_for_client', 'approved', 'declined'];
const FILTERS: (CrStatus | 'all')[] = ['all', ...STATUSES];
const SIZES: CrSize[] = ['major', 'medium', 'minor'];
const PAGE_SIZE = 50;
/** Status chip colours on the PM's page (tasks/myWork.css). */
const CHIP: Partial<Record<CrStatus, string>> = { in_review: ' is-in_progress', waiting_for_client: ' is-warn', approved: ' is-done', declined: ' is-blocked' };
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

  // The PM's page follows their dashboard; Managers and Account Managers keep the portfolio card below.
  if (user.role === 'pm') {
    return (
      <section className="page-body pm-desk pm-list" aria-labelledby="pm-crs-title">
        <div className="workdesk-heading">
          <h2 id="pm-crs-title">{t('Change Requests')}</h2>
        </div>
        <div className="workdesk-list">
          <div className="workdesk-controls">
            <div className="workdesk-views" role="group" aria-label={t('Filter by status')}>
              {FILTERS.map((f) => (
                <button key={f} type="button" aria-pressed={filter === f} onClick={() => { setStatus(f === 'all' ? '' : f); setPage(1); }}>
                  {t(f === 'all' ? 'All' : STATUS[f].label)} <span>{f === 'all' ? everything : counts[f] ?? 0}</span>
                </button>
              ))}
            </div>
            <div className="pm-list-tools">
              <select value={size} aria-label={t('Filter by size')} onChange={(e) => { setSize(e.target.value as CrSize | ''); setPage(1); }}>
                <option value="">{t('All sizes')}</option>
                {SIZES.map((z) => <option key={z} value={z}>{t(SIZE_LABEL[z])}</option>)}
              </select>
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Search by code, title or project')} aria-label={t('Search by code, title or project')} />
            </div>
          </div>
          {shown.length === 0 ? (
            <div className="workdesk-empty">
              <h3>{t(filtered ? 'No change requests match' : 'No change requests yet')}</h3>
              {filtered && <p>{t('Change the filters to see more.')}</p>}
            </div>
          ) : (
            <div className="pm-list-scroll">
              <table>
                <thead>
                  <tr>
                    <th scope="col">{t('Request')}</th>
                    <th scope="col">{t('Status')}</th>
                    <th scope="col">{t('Size')}</th>
                    <th scope="col">{t('Submitted by')}</th>
                    <th scope="col">{t('Submitted')}</th>
                    <th scope="col">{t('Decided')}</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={r.id}>
                      <th scope="row">
                        <Link to={requestPath(r)}>{r.title}</Link>
                        <small><code>{r.code}</code>{r.project.name}</small>
                      </th>
                      <td><span className={`workdesk-status${CHIP[r.status] ?? ''}`}><i aria-hidden="true" />{t(STATUS[r.status].label)}</span></td>
                      <td>{r.size ? t(SIZE_LABEL[r.size]) : '—'}</td>
                      <td>{r.submitted_by.name}</td>
                      <td>{formatDate(r.created_at.slice(0, 10), true)}</td>
                      <td>{r.decided_at ? formatDate(r.decided_at.slice(0, 10), true) : '—'}</td>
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
