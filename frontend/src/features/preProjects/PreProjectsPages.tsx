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
import { OfferPanel, OfferStatusBadge, PreProjectOffer } from './OfferSection';
import {
  usePreProject,
  usePreProjectOptions,
  usePreProjects,
  useProjectOffer,
  useUpdatePreProject,
  useUploadProjectOffer,
  type PreProject,
  type PreProjectPatch,
} from './preProjectsApi';
import './preProjects.css';

/** Where the Pre-Projects tab lives for the signed-in role. */
export function usePreProjectPaths() {
  const role = useAuth().user?.role;
  if (role === 'manager') return { list: paths.managerPreProjects, one: paths.managerPreProject };
  if (role === 'account_manager') return { list: paths.amPreProjects, one: paths.amPreProject };
  if (role === 'admin') return { list: paths.adminPreProjects, one: paths.adminPreProject };
  return { list: paths.preProjects, one: paths.preProject };
}

const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '-');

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
                  <td>{r.offer_status ? <OfferStatusBadge status={r.offer_status} /> : <span className="pp-muted">-</span>}</td>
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
  const query = usePreProject(id);
  if (query.isError) {
    const status = (query.error as { status?: number }).status;
    return status === 403 || status === 404 ? <Denied /> : <ErrorState title="We couldn’t load this Pre-Project" onRetry={() => void query.refetch()} />;
  }
  if (!query.data) return <LoadingState title="Loading Pre-Project" />;
  const r = query.data;
  return (
    <section className="pp" aria-label={r.client_name}>
      <Link className="pp-back" to={to.list}>← {t('All Pre-Projects')}</Link>
      <header className="pp-head">
        <div>
          <p className="pp-eyebrow">{r.code}</p>
          <h1 className="page-title" title={r.client_name}>{r.client_name}</h1>
        </div>
        <span className="pp-badge">{r.status}</span>
      </header>
      {!r.can_edit && <p className="pp-readonly" role="note">{t('You can view this Pre-Project but not change it.')}</p>}
      {r.project_id && <p className="pp-note">{t('A delivery project was created from the offer.')} <ProjectLink id={r.project_id} /></p>}
      {r.can_edit ? <PreProjectForm record={r} /> : <ReadOnlyHeader record={r} />}
      <PreProjectOffer recordId={r.id} clientName={r.client_name} />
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

function ReadOnlyHeader({ record: r }: { record: PreProject }) {
  const { t } = usePrefs();
  return (
    <dl className="pp-dl pp-header">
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
  );
}

/** Edit form: the Manager changes everything and assigns the PM and the AM; a PM edits their own record's content. */
function PreProjectForm({ record: r }: { record: PreProject }) {
  const { t } = usePrefs();
  const toast = useToast();
  const options = usePreProjectOptions().data;
  const update = useUpdatePreProject(r.id);
  const [f, setF] = useState({
    client_name: r.client_name,
    contact_name: r.contact_name ?? '',
    contact_position: r.contact_position ?? '',
    problem_statement: r.problem_statement ?? '',
    project_type: r.project_type ?? '',
    size_tier: r.size_tier ?? '',
    status: r.status,
    decision_date: r.decision_date ?? '',
    second_meeting_date: r.second_meeting_date ?? '',
    project_manager_id: r.project_manager?.id ?? '',
    account_manager_id: r.account_manager?.id ?? '',
  });
  const set = (patch: Partial<typeof f>) => setF({ ...f, ...patch });
  const orNull = (v: string) => (v === '' ? null : v);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const patch: PreProjectPatch = {
      client_name: f.client_name,
      contact_name: orNull(f.contact_name),
      contact_position: orNull(f.contact_position),
      problem_statement: orNull(f.problem_statement),
      project_type: orNull(f.project_type),
      size_tier: orNull(f.size_tier),
      status: f.status,
      decision_date: orNull(f.decision_date),
      second_meeting_date: orNull(f.second_meeting_date),
    };
    if (r.can_assign) {
      patch.project_manager_id = orNull(f.project_manager_id);
      patch.account_manager_id = orNull(f.account_manager_id);
    }
    update.mutate({ ...patch, version: r.version }, {
      onSuccess: () => toast.success(t('Pre-Project saved')),
      onError: (err) => toast.error(describeApiError(err, t('The Pre-Project could not be saved.'))),
    });
  };
  const pick = (values: string[] | undefined, current: string) => {
    const list = values ?? [];
    return current && !list.includes(current) ? [current, ...list] : list;
  };
  return (
    <form className="pp-card pp-form" onSubmit={submit}>
      <div className="pp-grid">
        <label>{t('Client')}<input className="input" required value={f.client_name} maxLength={200} onChange={(e) => set({ client_name: e.target.value })} /></label>
        <label>{t('Contact person')}<input className="input" value={f.contact_name} maxLength={200} onChange={(e) => set({ contact_name: e.target.value })} /></label>
        <label>{t('Position')}<input className="input" value={f.contact_position} maxLength={200} onChange={(e) => set({ contact_position: e.target.value })} /></label>
        <label>{t('Account Manager')}
          <select className="input" value={f.account_manager_id} disabled={!r.can_assign} onChange={(e) => set({ account_manager_id: e.target.value })}>
            <option value="">{t('Not assigned')}</option>
            {(options?.account_managers ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label>{t('Project Manager')}
          <select className="input" value={f.project_manager_id} disabled={!r.can_assign} onChange={(e) => set({ project_manager_id: e.target.value })}>
            <option value="">{t('Not assigned')}</option>
            {(options?.project_managers ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label>{t('Status')}
          <select className="input" value={f.status} onChange={(e) => set({ status: e.target.value })}>
            {pick(options?.statuses, f.status).map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        <label>{t('Project type')}
          <select className="input" value={f.project_type} onChange={(e) => set({ project_type: e.target.value })}>
            <option value="">-</option>
            {pick(options?.project_types, f.project_type).map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        <label>{t('Size tier')}
          <select className="input" value={f.size_tier} onChange={(e) => set({ size_tier: e.target.value })}>
            <option value="">-</option>
            {pick(options?.size_tiers, f.size_tier).map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        <label>{t('Client’s target decision date')}<input className="input" type="date" value={f.decision_date} onChange={(e) => set({ decision_date: e.target.value })} /></label>
        <label>{t('Date of the 2nd meeting')}<input className="input" type="date" value={f.second_meeting_date} onChange={(e) => set({ second_meeting_date: e.target.value })} /></label>
      </div>
      <label>{t('Problem statement')}<textarea className="input" rows={4} value={f.problem_statement} maxLength={10000} onChange={(e) => set({ problem_statement: e.target.value })} /></label>
      <div className="pp-actions">
        <button type="submit" className="btn" disabled={update.isPending}>{update.isPending ? t('Saving…') : t('Save')}</button>
      </div>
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

/** Project Offer tab of a delivery project: view and upload / replace (Manager, lead PM); view only for the client's Account Manager. */
export function ProjectOfferPage() {
  const { projectId = '' } = useParams();
  const { t } = usePrefs();
  const query = useProjectOffer(projectId);
  const upload = useUploadProjectOffer(projectId);
  if (query.isError) {
    const status = (query.error as { status?: number }).status;
    return status === 403 ? <EmptyState title="You do not have access to the offer" text={t('The offer of a project is for the Manager, the project’s Project Manager and its Account Manager.')} /> : <ErrorState title="We couldn’t load the offer" onRetry={() => void query.refetch()} />;
  }
  return (
    <div className="pp pp-embedded">
      <OfferPanel
        state={query.data}
        loading={query.isLoading}
        error={false}
        refetch={() => void query.refetch()}
        clientName=""
        upload={(file, version) => upload.mutateAsync({ file, version })}
        uploading={upload.isPending}
      />
    </div>
  );
}
