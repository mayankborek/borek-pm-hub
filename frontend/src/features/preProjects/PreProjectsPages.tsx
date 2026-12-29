import { useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { ListPager, useDebounced } from '@/features/admin/AdminUi';
import { useAuth } from '@/features/auth/AuthContext';
import { Icon } from '@/features/client/icons';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { CreatePreProjectDialog } from './PreProjectCreate';
import { PreProjectDocuments } from './PreProjectDocuments';
import { LockIcon, OfferMissing } from './OfferNotes';
import { DeliveryProjectOffer, OfferStatusBadge, PreProjectOffer } from './OfferSection';
import {
  usePreProject,
  usePreProjectOptions,
  usePreProjects,
  useProjectOffer,
  useUpdatePreProject,
  type PreProject,
} from './preProjectsApi';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/dashboard/pmList.css';
import '@/features/accountManager/amDesk.css';
import './preProjects.css';
import './pmPreProjects.css';
import './adminPreProjects.css';

const PAGE_SIZE = 15;

/** Where the Pre-Projects tab lives for the signed-in role. */
export function usePreProjectPaths() {
  const role = useAuth().user?.role;
  if (role === 'manager') return { list: paths.managerPreProjects, one: paths.managerPreProject };
  if (role === 'account_manager') return { list: paths.amPreProjects, one: paths.amPreProject };
  if (role === 'admin') return { list: paths.adminPreProjects, one: paths.adminPreProject };
  return { list: paths.preProjects, one: paths.preProject };
}

export const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '-');

/** Status chip colours for the built-in statuses on the PM's and Administrator's lists; ones the Administrator adds stay grey. */
export const PRE_PROJECT_CHIP: Record<string, string> = { Qualified: ' is-in_progress', 'Offer in preparation': ' is-warn', 'Offer sent': ' is-in_progress', Won: ' is-done', Lost: ' is-blocked' };

/** An unauthorised or missing record: 403 / 404 from the server. */
function Denied() {
  const { t } = usePrefs();
  return <EmptyState title="You do not have access to this Pre-Project" text={t('Pre-Projects are shown to the Manager, to their Project Manager and to their Account Manager.')} />;
}

export function PreProjectsPage() {
  return useAuth().user?.role === 'pm' ? <PmPreProjects /> : <StaffPreProjects />;
}

/** Manager and Account Manager: the shared list card in the look of their other lists. */
function StaffPreProjects() {
  const { t } = usePrefs();
  // The list's own first request; it also says whether they may add one.
  const first = usePreProjects({ q: '', status: '', page: 1, pageSize: PAGE_SIZE });
  const [creating, setCreating] = useState(false);
  return (
    <section className="workdesk pm-desk pm-list am-desk am-table pm-pre-list" aria-labelledby="pre-projects-title">
      <header className="workdesk-heading">
        <h2 id="pre-projects-title">{t('Pre-Projects')}</h2>
        {first.data?.can_create && <button type="button" className="btn" onClick={() => setCreating(true)}>{t('Create Pre-Project')}</button>}
      </header>
      {creating && <CreatePreProjectDialog onClose={() => setCreating(false)} />}
      <PreProjectList />
    </section>
  );
}

/** The list card with search, status filter and paging, for the Administrator, the Manager and the Account Manager. */
export function PreProjectList() {
  const { t } = usePrefs();
  const role = useAuth().user?.role;
  // An Account Manager only sees their own, so their name in every row says nothing.
  const showAm = role !== 'account_manager';
  const to = usePreProjectPaths();
  const options = usePreProjectOptions();
  const [q, setQ] = useState('');
  const search = useDebounced(q.trim());
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const list = usePreProjects({ q: search, status, page, pageSize: PAGE_SIZE });
  const items = list.data?.items ?? [];
  const total = list.data?.total ?? 0;
  const filtered = !!(q.trim() || status);
  const clearFilters = () => {
    setQ('');
    setStatus('');
    setPage(1);
  };

  return (
    <section className="workdesk-list" aria-label={t('Pre-Projects')}>
      <div className="workdesk-controls">
        <div className="pm-list-tools">
          <label className="workdesk-search">
            <Icon name="search" />
            <input type="search" placeholder={t('Search client, code or contact')} aria-label={t('Search client, code or contact')} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
          </label>
          <select value={status} aria-label={t('Filter by status')} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
            <option value="">{t('All statuses')}</option>
            {(options.data?.statuses ?? []).map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
      </div>
      {list.isError && (
        <div className="workdesk-empty" role="alert">
          <h3>{t('We couldn’t load the Pre-Projects')}</h3>
          <p>{describeApiError(list.error, t('Check your connection and try again.'))}</p>
          <button type="button" onClick={() => void list.refetch()}>{t('Try again')}</button>
        </div>
      )}
      {list.isPending && <div className="workdesk-empty" role="status">{t('Loading Pre-Projects')}</div>}
      {list.data && !items.length && (
        <div className="workdesk-empty">
          <h3>{t(filtered ? 'No Pre-Projects match' : 'No Pre-Projects yet')}</h3>
          {filtered ? <button type="button" onClick={clearFilters}>{t('Clear filters')}</button> : <p>{t(role === 'admin' ? 'Qualified leads from Borek Pitch show up here.' : 'There is nothing here yet, or nothing assigned to you.')}</p>}
        </div>
      )}
      {items.length > 0 && (
        <div className="pm-list-scroll">
          <table aria-busy={list.isFetching}>
            <thead>
              <tr>
                <th scope="col">{t('Client')}</th>
                <th scope="col">{t('Status')}</th>
                <th scope="col">{t('Type')}</th>
                <th scope="col">{t('Project Manager')}</th>
                {showAm && <th scope="col">{t('Account Manager')}</th>}
                <th scope="col">{t('Decision by')}</th>
                <th scope="col">{t('Offer')}</th>
                <td />
              </tr>
            </thead>
            <tbody>
              {items.map((r) => (
                <tr key={r.id}>
                  <th scope="row">
                    <Link to={to.one(r.id)}>{r.client_name}</Link>
                    <small><code>{r.code}</code>{r.contact_name}</small>
                  </th>
                  <td><span className={`workdesk-status${PRE_PROJECT_CHIP[r.status] ?? ''}`}><i aria-hidden="true" />{r.status}</span></td>
                  <td>{[r.project_type, r.size_tier].filter(Boolean).join(' · ') || '–'}</td>
                  <td>{r.project_manager?.name ?? t('Not assigned')}</td>
                  {showAm && <td>{r.account_manager?.name ?? t('Not assigned')}</td>}
                  <td>{r.decision_date ? day(r.decision_date) : '–'}</td>
                  <td>{r.offer_missing ? <OfferMissing /> : r.offer_status ? <OfferStatusBadge status={r.offer_status} /> : t('Not sent yet')}</td>
                  <td className="go"><Icon name="arrow" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ListPager
        paged={{ shown: items, start: (page - 1) * PAGE_SIZE, current: page, pages: Math.max(1, Math.ceil(total / PAGE_SIZE)), total, setPage }}
        label="Showing {from}–{to} of {total} Pre-Projects"
      />
    </section>
  );
}

/** The PM's list follows their dashboard. */
function PmPreProjects() {
  const { t } = usePrefs();
  const to = usePreProjectPaths();
  const options = usePreProjectOptions();
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const list = usePreProjects({ q, status, page });
  const [creating, setCreating] = useState(false);
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;

  return (
    <section className="page-body pm-desk pm-list pm-pre-list" aria-labelledby="pm-pre-title">
      <div className="workdesk-heading">
        <h2 id="pm-pre-title">{t('Pre-Projects')}</h2>
        {list.data?.can_create && <button type="button" className="btn" onClick={() => setCreating(true)}>{t('Create Pre-Project')}</button>}
      </div>
      {creating && <CreatePreProjectDialog onClose={() => setCreating(false)} />}
      <div className="workdesk-list">
        <div className="workdesk-controls">
          <div className="pm-list-tools">
            <input type="search" aria-label={t('Search')} placeholder={t('Search client, code or contact')} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
            <select aria-label={t('Status')} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
              <option value="">{t('All statuses')}</option>
              {(options.data?.statuses ?? []).map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
        </div>
        {list.isError ? (
          <div className="workdesk-empty" role="alert">
            <h3>{t('We couldn’t load the Pre-Projects')}</h3>
            <p>{t('Check your connection and try again.')}</p>
            <button type="button" onClick={() => void list.refetch()}>{t('Try again')}</button>
          </div>
        ) : !list.data ? (
          <div className="workdesk-empty" role="status"><p>{t('Loading Pre-Projects')}</p></div>
        ) : list.data.items.length === 0 ? (
          <div className="workdesk-empty">
            <h3>{t(q.trim() || status ? 'No Pre-Projects match' : 'No Pre-Projects')}</h3>
            <p>{t(q.trim() || status ? 'Change the filters to see more.' : 'There is nothing here yet, or nothing assigned to you.')}</p>
          </div>
        ) : (
          <div className="pm-list-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t('Client')}</th>
                  <th scope="col">{t('Status')}</th>
                  <th scope="col">{t('Type')}</th>
                  <th scope="col">{t('Size')}</th>
                  <th scope="col">{t('Account Manager')}</th>
                  <th scope="col">{t('Decision by')}</th>
                  <th scope="col">{t('Offer')}</th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((r) => (
                  <tr key={r.id}>
                    <th scope="row">
                      <Link to={to.one(r.id)}>{r.client_name}</Link>
                      <small><code>{r.code}</code>{r.contact_name}</small>
                    </th>
                    <td><span className={`workdesk-status${PRE_PROJECT_CHIP[r.status] ?? ''}`}><i aria-hidden="true" />{r.status}</span></td>
                    <td>{r.project_type ?? '—'}</td>
                    <td>{r.size_tier ?? '—'}</td>
                    <td>{r.account_manager?.name ?? t('Not assigned')}</td>
                    <td>{r.decision_date ? day(r.decision_date) : '—'}</td>
                    <td>{r.offer_missing ? <OfferMissing /> : r.offer_status ? <OfferStatusBadge status={r.offer_status} /> : t('Not sent yet')}</td>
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

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="pp-field"><dt>{label}</dt><dd>{children}</dd></div>;
}

/** Detail: the header (client, contact and position, AM, PM, problem statement, type, size tier, decision date, 2nd meeting, status) and the Project Offer. */
export function PreProjectDetailPage() {
  const { id } = useParams();
  const { t } = usePrefs();
  const to = usePreProjectPaths();
  const query = usePreProject(id);
  if (query.isError) {
    const status = (query.error as { status?: number }).status;
    return status === 403 || status === 404 ? <Denied /> : <ErrorState title="We couldn’t load this Pre-Project" onRetry={() => void query.refetch()} />;
  }
  if (!query.data) return <LoadingState title="Loading Pre-Project" />;
  const r = query.data;
  return (
    <section className="pp pm-pre" aria-label={r.client_name}>
      <Link className="pp-back" to={to.list}>← {t('All Pre-Projects')}</Link>
      <header className="pp-head">
        <div>
          <p className="pp-eyebrow">{r.code}</p>
          <h1 className="page-title" title={r.client_name}>{r.client_name}</h1>
        </div>
        <span className={`workdesk-status${PRE_PROJECT_CHIP[r.status] ?? ' is-plain'}`}><i aria-hidden="true" />{r.status}</span>
      </header>
      {r.project_id && <p className="pp-note">{t('A delivery project was created from the offer.')} <ProjectLink id={r.project_id} /></p>}
      <LockedDetails record={r} />
      {r.can_assign && <AssignForm record={r} />}
      <PreProjectOffer recordId={r.id} clientName={r.client_name} pmName={r.project_manager?.name ?? null} />
      <PreProjectDocuments recordId={r.id} />
    </section>
  );
}

function ProjectLink({ id }: { id: string }) {
  const { t } = usePrefs();
  const role = useAuth().user?.role;
  const to = role === 'manager' ? paths.managerProject(id) : role === 'account_manager' ? paths.amProject(id) : paths.project(id);
  return <Link to={to}>{t('Open project')}</Link>;
}

function LockedDetails({ record: r }: { record: PreProject }) {
  const { t } = usePrefs();
  return (
    <section className="pp-header" aria-label={t('Details')}>
      <p className="pp-locked"><LockIcon />{t('Details are locked')}</p>
      <dl className="pp-dl">
        <Field label={t('Client')}>{r.client_name}</Field>
        <Field label={t('Contact person')}>{r.contact_name ?? '-'}{r.contact_position ? `, ${r.contact_position}` : ''}</Field>
        <Field label={t('Account Manager')}>{r.account_manager?.name ?? t('Not assigned')}</Field>
        <Field label={t('Project Manager')}>{r.project_manager?.name ?? t('Not assigned')}</Field>
        <Field label={t('Problem statement')}>{r.problem_statement ?? '-'}</Field>
        <Field label={t('Project type')}>{r.project_type ?? '-'}</Field>
        <Field label={t('Size tier')}>{r.size_tier ?? '-'}</Field>
        <Field label={t('Client’s target decision date')}>{day(r.decision_date)}</Field>
        <Field label={t('Date of the 2nd meeting')}>{day(r.second_meeting_date)}</Field>
        <Field label={t('Status')}>{r.status}</Field>
      </dl>
    </section>
  );
}

/** The one thing that is not locked, for the Manager only: who the Project Manager is. */
function AssignForm({ record: r }: { record: PreProject }) {
  const { t } = usePrefs();
  const toast = useToast();
  const options = usePreProjectOptions().data;
  const update = useUpdatePreProject(r.id);
  const [pm, setPm] = useState(r.project_manager?.id ?? '');
  const list = options?.project_managers ?? [];
  const current = r.project_manager;
  const managers = current && !list.some((p) => p.id === current.id) ? [current, ...list] : list;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    update.mutate({ project_manager_id: pm || null, version: r.version }, {
      onSuccess: () => toast.success(t('Pre-Project saved')),
      onError: (err) => toast.error(describeApiError(err, t('The Pre-Project could not be saved.'))),
    });
  };
  return (
    <form className="pp-card pp-form pp-assign" onSubmit={submit}>
      <label>{t('Project Manager')}
        <select className="input" value={pm} onChange={(e) => setPm(e.target.value)}>
          <option value="">{t('Not assigned')}</option>
          {managers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </label>
      <button type="submit" className="btn" disabled={pm === (current?.id ?? '') || update.isPending}>{t(update.isPending ? 'Saving…' : 'Save')}</button>
    </form>
  );
}

// --- The offer of a delivery project (Manager workspace; PM and AM view) ------------------------

/** Project Offer tab of a delivery project: view; the Manager and the client's Account Manager add one while there is none. */
export function ProjectOfferPage() {
  const { projectId = '' } = useParams();
  const { t } = usePrefs();
  const query = useProjectOffer(projectId);
  if (query.isError) {
    const status = (query.error as { status?: number }).status;
    return status === 403 ? <EmptyState title="You do not have access to the offer" text={t('The offer of a project is for the Manager, the project’s Project Manager and its Account Manager.')} /> : <ErrorState title="We couldn’t load the offer" onRetry={() => void query.refetch()} />;
  }
  return (
    <div className="pp pp-embedded">
      <div className="pm-tab-head"><h2>{t('Project Offer')}</h2></div>
      <DeliveryProjectOffer projectId={projectId} state={query.data} loading={query.isLoading} refetch={() => void query.refetch()} />
    </div>
  );
}
