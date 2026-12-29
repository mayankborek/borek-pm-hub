import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useUrlFilter } from '@/shared/useUrlFilter';
import { FilterSelect } from '@/shared/ui/FilterSelect';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { ListPager } from '@/features/admin/AdminUi';
import { useAuth } from '@/features/auth/AuthContext';
import type { CrStatus } from '@/features/client/changeRequestsApi';
import { Icon } from '@/features/client/icons';
import { SIZE_LABEL } from './ClientProjectRequest';
import { STATUS } from './ProjectChangeRequestsPage';
import { useAllChangeRequests, type CrSize, type PortfolioCr } from './changeRequestsStaffApi';
import { formatDate } from '@/features/projects/projectUi';
import '@/features/accountManager/am.css';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/dashboard/pmList.css';
import '@/features/accountManager/amDesk.css';

const STATUSES: CrStatus[] = ['pending', 'in_review', 'waiting_for_client', 'approved', 'declined'];
const FILTERS: (CrStatus | 'all')[] = ['all', ...STATUSES];
const SIZES: CrSize[] = ['major', 'medium', 'minor'];
const PM_PAGE_SIZE = 50;
/** Rows per page for Managers and Account Managers, as on the other lists. */
const PAGE_SIZE = 15;
/** Status chip colours on the PM's page (tasks/myWork.css). */
const CHIP: Partial<Record<CrStatus, string>> = { in_review: ' is-in_progress', waiting_for_client: ' is-warn', approved: ' is-done', declined: ' is-blocked' };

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

  const pageSize = user?.role === 'pm' ? PM_PAGE_SIZE : PAGE_SIZE;

  // Wait for a pause in typing before asking the server.
  useEffect(() => {
    const id = setTimeout(() => {
      setSearch(q.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(id);
  }, [q]);

  const list = useAllChangeRequests({ status: status || undefined, size: size || undefined, q: search, page, page_size: pageSize });

  if (!user) return null;
  if (list.isError) return <ErrorState title="We couldn’t load the change requests" onRetry={() => void list.refetch()} />;
  if (!list.data) return <LoadingState title="Loading change requests" />;

  const { items: shown, total, counts } = list.data;
  const everything = counts.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const filtered = filter !== 'all' || size !== '' || search !== '';

  const openRequest = user.role === 'manager' ? paths.managerChangeRequest : user.role === 'pm' ? paths.projectChangeRequest : paths.amChangeRequest;
  const requestPath = (r: PortfolioCr) => openRequest(r.project.id, r.id);

  // The PM's page follows their dashboard; Managers and Account Managers get the Task List's table below.
  if (user.role === 'pm') {
    return (
      <section className="page-body pm-desk pm-list" aria-labelledby="pm-crs-title">
        <div className="workdesk-heading">
          <h2 id="pm-crs-title">{t('Change Requests')}</h2>
        </div>
        <div className="workdesk-list">
          <div className="workdesk-controls">
            <div className="pm-list-tools">
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Search by code, title or project')} aria-label={t('Search by code, title or project')} />
              <FilterSelect label="Filter by status" options={FILTERS.map((f) => [f, f === 'all' ? 'All statuses' : STATUS[f].label, f === 'all' ? everything : counts[f] ?? 0] as const)} value={filter} onChange={(f) => { setStatus(f === 'all' ? '' : f); setPage(1); }} />
              <FilterSelect label="Filter by size" options={[['', 'All sizes'], ...SIZES.map((z) => [z, SIZE_LABEL[z]] as const)]} value={size} onChange={(z) => { setSize(z); setPage(1); }} />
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

  const clear = () => {
    setStatus('');
    setSize('');
    setQ('');
    setSearch('');
    setPage(1);
  };
  return (
    <section className="workdesk pm-desk pm-list am-desk am-table" aria-labelledby="all-crs-title">
      <header className="workdesk-heading">
        <h2 id="all-crs-title">{t('Change Requests')}</h2>
      </header>
      <div className="workdesk-list">
        <div className="workdesk-controls">
          <div className="pm-list-tools">
            <label className="workdesk-search">
              <Icon name="search" />
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Search by code, title or project')} aria-label={t('Search by code, title or project')} />
            </label>
            <select value={status} aria-label={t('Filter by status')} onChange={(e) => { setStatus(e.target.value as CrStatus | ''); setPage(1); }}>
              <option value="">{t('All statuses')} ({everything})</option>
              {STATUSES.map((s) => <option key={s} value={s}>{t(STATUS[s].label)} ({counts[s] ?? 0})</option>)}
            </select>
            <select value={size} aria-label={t('Filter by size')} onChange={(e) => { setSize(e.target.value as CrSize | ''); setPage(1); }}>
              <option value="">{t('All sizes')}</option>
              {SIZES.map((z) => <option key={z} value={z}>{t(SIZE_LABEL[z])}</option>)}
            </select>
          </div>
        </div>
        {shown.length === 0 ? (
          <div className="workdesk-empty">
            <h3>{t(filtered ? 'No change requests match' : 'No change requests yet')}</h3>
            {filtered && <button type="button" onClick={clear}>{t('Clear filters')}</button>}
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
                  <td />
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
                    <td className="go"><Icon name="arrow" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <ListPager paged={{ shown, start: (page - 1) * pageSize, current: page, pages, total, setPage }} label="Showing {from}–{to} of {total} requests" />
      </div>
    </section>
  );
}
