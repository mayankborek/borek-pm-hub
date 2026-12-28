import { useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { api, describeApiError } from '@/shared/api/client';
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
import './preProjects.css';
import './pmPreProjects.css';

/** Where the Pre-Projects tab lives for the signed-in role. */
export function usePreProjectPaths() {
  const role = useAuth().user?.role;
  if (role === 'manager') return { list: paths.managerPreProjects, one: paths.managerPreProject };
  if (role === 'account_manager') return { list: paths.amPreProjects, one: paths.amPreProject };
  if (role === 'admin') return { list: paths.adminPreProjects, one: paths.adminPreProject };
  return { list: paths.preProjects, one: paths.preProject };
}

const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '-');

/** Status chip colours for the built-in statuses on the PM's list; ones the Administrator adds stay grey. */
const CHIP: Record<string, string> = { Qualified: ' is-in_progress', 'Offer in preparation': ' is-warn', 'Offer sent': ' is-in_progress', Won: ' is-done', Lost: ' is-blocked' };

/** An unauthorised or missing record: 403 / 404 from the server. */
function Denied() {
  const { t } = usePrefs();
  return <EmptyState title="You do not have access to this Pre-Project" text={t('Pre-Projects are shown to the Manager, to their Project Manager and to their Account Manager.')} />;
}

export function PreProjectsPage() {
  const { t } = usePrefs();
  const role = useAuth().user?.role;
  const to = usePreProjectPaths();
  const options = usePreProjectOptions();
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const list = usePreProjects({ q, status, page });
  const [creating, setCreating] = useState(false);
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;

  // The PM's list follows their dashboard; the other roles keep the plain table below.
  if (role === 'pm') {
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
                      <td><span className={`workdesk-status${CHIP[r.status] ?? ''}`}><i aria-hidden="true" />{r.status}</span></td>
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

  return (
    <section className="pp" aria-label={t('Pre-Projects')}>
      <header className="pp-head">
        <div>
          <h1 className="page-title">{t('Pre-Projects')}</h1>
          <p className="page-desc">{t('Qualified leads from Borek Pitch, before there is a delivery project.')}</p>
        </div>
        {role === 'admin' && <a className="btn secondary" href="#settings">{t('Settings')}</a>}
        {list.data?.can_create && <button type="button" className="btn" onClick={() => setCreating(true)}>{t('Create Pre-Project')}</button>}
      </header>
      {creating && <CreatePreProjectDialog onClose={() => setCreating(false)} />}
      <div className="toolbar pp-filters">
        <input className="input" type="search" aria-label={t('Search')} placeholder={t('Search client, code or contact')} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        <select className="input" aria-label={t('Status')} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">{t('All statuses')}</option>
          {(options.data?.statuses ?? []).map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
      </div>
      {list.isError && <ErrorState title="We couldn’t load the Pre-Projects" onRetry={() => void list.refetch()} />}
      {list.isLoading && <LoadingState title="Loading Pre-Projects" />}
      {list.data && list.data.items.length === 0 && <EmptyState title="No Pre-Projects" text={t('There is nothing here yet, or nothing assigned to you.')} />}
      {list.data && list.data.items.length > 0 && (
        <div className="table-wrap">
          <table className="table pp-table">
            <thead>
              <tr>
                <th>{t('Client')}</th><th>{t('Status')}</th><th>{t('Type')}</th><th>{t('Size')}</th><th>{t('PM')}</th><th>{t('AM')}</th><th>{t('Decision by')}</th><th>{t('Offer')}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((r) => (
                <tr key={r.id}>
                  <td className="pp-first"><Link to={to.one(r.id)} title={r.client_name}>{r.client_name}</Link><small>{r.code}</small></td>
                  <td>{r.status}</td>
                  <td>{r.project_type ?? '-'}</td>
                  <td>{r.size_tier ?? '-'}</td>
                  <td title={r.project_manager?.name}>{r.project_manager?.name ?? t('Not assigned')}</td>
                  <td title={r.account_manager?.name}>{r.account_manager?.name ?? t('Not assigned')}</td>
                  <td>{day(r.decision_date)}</td>
                  <td>{r.offer_missing ? <OfferMissing /> : r.offer_status ? <OfferStatusBadge status={r.offer_status} /> : <span className="pp-muted">{t('Not sent yet')}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <div className="pp-pager">
          <button type="button" className="btn secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('Previous')}</button>
          <span>{page} / {pages}</span>
          <button type="button" className="btn secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t('Next')}</button>
        </div>
      )}
      {role === 'admin' && <PreProjectSettings />}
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
  const isPm = useAuth().user?.role === 'pm';
  const query = usePreProject(id);
  if (query.isError) {
    const status = (query.error as { status?: number }).status;
    return status === 403 || status === 404 ? <Denied /> : <ErrorState title="We couldn’t load this Pre-Project" onRetry={() => void query.refetch()} />;
  }
  if (!query.data) return <LoadingState title="Loading Pre-Project" />;
  const r = query.data;
  return (
    <section className={isPm ? 'pp pm-pre' : 'pp'} aria-label={r.client_name}>
      <Link className="pp-back" to={to.list}>← {t('All Pre-Projects')}</Link>
      <header className="pp-head">
        <div>
          <p className="pp-eyebrow">{r.code}</p>
          <h1 className="page-title" title={r.client_name}>{r.client_name}</h1>
        </div>
        {isPm ? <span className={`workdesk-status${CHIP[r.status] ?? ' is-plain'}`}><i aria-hidden="true" />{r.status}</span> : <span className="pp-badge">{r.status}</span>}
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

// --- Administrator: the picklists of the tab; who sees and edits is in role access ------------

interface Picklist { key: string; label: string; protected: boolean; values: { id: string | null; value: string; position: number; is_active: boolean; version: number | null }[] }
const LISTS = ['pre_project_type', 'pre_project_size', 'pre_project_status'];
const STARTS: Record<string, string[]> = {
  pre_project_type: ['Fixed price', 'Time and material', 'Retainer'],
  pre_project_size: ['S', 'M', 'L', 'XL'],
  pre_project_status: ['New', 'Qualified', 'Offer in preparation', 'Offer sent', 'Won', 'Lost'],
};

/** The Administrator configures the picklists for project type, size tier and status, and opens role access to decide which roles see and edit Pre-Projects. Never the content of a record. */
function PreProjectSettings() {
  const { t } = usePrefs();
  const toast = useToast();
  const qc = useQueryClient();
  const lists = useQuery({ queryKey: ['picklists', 'admin'], queryFn: () => api<Picklist[]>('/picklists') });
  const [draft, setDraft] = useState<Record<string, string>>({});
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['picklists'] }); void qc.invalidateQueries({ queryKey: ['pre-projects', 'options'] }); };
  const add = async (key: string, value: string) => {
    try {
      await api(`/admin/picklists/${key}/values`, { method: 'POST', body: JSON.stringify({ value }) });
      setDraft((d) => ({ ...d, [key]: '' }));
      refresh();
    } catch (err) {
      toast.error(describeApiError(err, t('The value could not be added.')));
    }
  };
  const patch = async (key: string, id: string, version: number, body: object) => {
    try {
      await api(`/admin/picklists/${key}/values/${id}`, { method: 'PATCH', body: JSON.stringify({ version, ...body }) });
      refresh();
    } catch (err) {
      toast.error(describeApiError(err, t('The value could not be changed.')));
    }
  };
  return (
    <section id="settings" className="pp-card" aria-label={t('Pre-Project settings')}>
      <header className="pp-card-head"><h3>{t('Pre-Project settings')}</h3></header>
      <p className="pp-muted">{t('Which roles can see and edit Pre-Projects is set in role access and permissions. The Administrator does not edit the content of a Pre-Project.')} <Link to={paths.adminRoles}>{t('Open role access')}</Link></p>
      {lists.isLoading && <LoadingState title="Loading" />}
      {lists.isError && <ErrorState title="We couldn’t load the lists" onRetry={() => void lists.refetch()} />}
      <div className="pp-lists">
        {(lists.data ?? []).filter((l) => LISTS.includes(l.key)).map((l) => (
          <div key={l.key} className="pp-list">
            <h4>{t(l.label)}</h4>
            {l.values.length === 0 && (
              <p className="pp-muted">
                {t('The built-in start values are in use.')}{' '}
                <button type="button" className="pp-link" onClick={async () => { for (const v of STARTS[l.key]) await add(l.key, v); }}>{t('Save them as the list')}</button>
              </p>
            )}
            <ul>
              {l.values.map((v) => (
                <li key={v.id} className={v.is_active ? undefined : 'pp-off'}>
                  <span>{v.value}</span>
                  <button type="button" className="pp-link" onClick={() => v.id && v.version && patch(l.key, v.id, v.version, { is_active: !v.is_active })}>{v.is_active ? t('Hide') : t('Show')}</button>
                </li>
              ))}
            </ul>
            <form onSubmit={(e) => { e.preventDefault(); const value = (draft[l.key] ?? '').trim(); if (value) void add(l.key, value); }}>
              <input className="input" aria-label={t('New value')} value={draft[l.key] ?? ''} maxLength={100} onChange={(e) => setDraft({ ...draft, [l.key]: e.target.value })} />
              <button type="submit" className="btn secondary">{t('Add')}</button>
            </form>
          </div>
        ))}
      </div>
    </section>
  );
}

// --- The offer of a delivery project (Manager workspace; PM and AM view) ------------------------

/** Project Offer tab of a delivery project: view; the Manager and the client's Account Manager add one while there is none. */
export function ProjectOfferPage() {
  const { projectId = '' } = useParams();
  const { t } = usePrefs();
  const query = useProjectOffer(projectId);
  const isPm = useAuth().user?.role === 'pm';
  if (query.isError) {
    const status = (query.error as { status?: number }).status;
    return status === 403 ? <EmptyState title="You do not have access to the offer" text={t('The offer of a project is for the Manager, the project’s Project Manager and its Account Manager.')} /> : <ErrorState title="We couldn’t load the offer" onRetry={() => void query.refetch()} />;
  }
  return (
    <div className="pp pp-embedded">
      {isPm && <div className="pm-tab-head"><h2>{t('Project Offer')}</h2></div>}
      <DeliveryProjectOffer projectId={projectId} state={query.data} loading={query.isLoading} refetch={() => void query.refetch()} />
    </div>
  );
}
