import { useAuth } from '@/features/auth/AuthContext';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useStaffPaths } from '@/app/staffPaths';
import { ApiError, describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { useProjectContext } from '@/features/projects/ProjectLayout';
import { useProjectMembers, useProjectStatuses } from '@/features/tasks/tasksApi';
import { ReportSections, WrittenSections } from './ReportSections';
import { PeriodFields } from './AiReportFields';
import {
  downloadStaffReportPdf,
  useAiReports,
  useDeleteReport,
  useReportOptions,
  useCreateReport,
  useReportSprints,
  useShareReport,
  useStaffReport,
  useStaffReports,
  useUpdateReport,
  type Audience,
  type PeriodKind,
  type ReportFilters,
  type ReportBrief,
  type ReportKind,
  type ReportSide,
  type ReportSettings,
  type StaffReport,
} from './reportsStaffApi';
import './reports.css';

export const KIND_LABEL: Record<ReportKind, string> = {
  tasks: 'Task report',
  milestones: 'Milestone report',
  change_requests: 'Change request report',
  project_status: 'Project status report',
  other: 'Custom report',
};
const KINDS = Object.keys(KIND_LABEL) as ReportKind[];
const KIND_CHOICE: Record<ReportKind, [string, string]> = {
  tasks: ['Tasks', 'Status, priorities and completed work'],
  milestones: ['Milestones', 'Delivery dates and progress'],
  change_requests: ['Change requests', 'Requests and review decisions'],
  project_status: ['Project status', 'Overall health and key updates'],
  other: ['Other', 'Your own analysis and free notes'],
};
const AI_CHOICE: [string, string] = ['Other (AI)', 'Describe what you need and AI builds it from the project data'];

/** What the server says when AI could not write the report, in the user's language. */
const AI_PROBLEMS: Record<string, string> = {
  AI_UNAVAILABLE: 'The report could not be written now. Try again later.',
  AI_DECLINED: 'This report could not be written. Describe it in other words.',
  AI_LIMIT: 'You have reached the number of AI reports for today. Try tomorrow.',
};
const aiProblem = (err: unknown) => {
  const code = err instanceof ApiError ? (err.body as { error?: { code?: string } } | undefined)?.error?.code : undefined;
  return code ? AI_PROBLEMS[code] : undefined;
};
const AUDIENCE_LABEL: Record<Audience, string> = { project_manager: 'Project Manager', account_manager: 'Account Manager', client: 'Client', manager: 'Manager' };
const AUDIENCES: Record<ReportSide, Audience[]> = { team: ['account_manager', 'client', 'manager'], client: ['project_manager', 'account_manager', 'manager'] };
const SLICE_COLOR: Record<string, string> = { done: '#17785a', in_progress: '#3b6bdb', todo: '#868a9e', backlog: '#b4b7c6', blocked: '#c43d3d' };
const NAME_COLOR: Record<string, string> = { 'code review': '#7b4fc4', testing: '#e07b00' };

const long = (iso: string) => new Date(iso).toLocaleDateString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
const today = () => new Date().toISOString().slice(0, 10);

/** "24–30 Oct 2026", "09 Nov 2026 – 15 Nov 2026" or "Overall". */
export function periodText(r: Pick<ReportBrief, 'period_kind' | 'period_start' | 'period_end'>, overall: string) {
  if (!r.period_start || !r.period_end) return overall;
  const [a, b] = [new Date(r.period_start), new Date(r.period_end)];
  return a.getUTCMonth() === b.getUTCMonth() && a.getUTCFullYear() === b.getUTCFullYear() && a.getUTCDate() !== b.getUTCDate()
    ? `${String(a.getUTCDate()).padStart(2, '0')}–${long(r.period_end)}`
    : `${long(r.period_start)} – ${long(r.period_end)}`;
}

const isShared = (r: ReportBrief) => r.shared_with.length > 0;

export function StateBadge({ report }: { report: ReportBrief }) {
  const { t } = usePrefs();
  return isShared(report) ? (
    <span className="rep-draft rep-shared"><i />{t('Shared')}</span>
  ) : (
    <span className="rep-draft"><i />{t('Draft')}</span>
  );
}

/** Reports tab: the report library with a Generate dialog. Reports stay with the team until shared. */
export function ProjectReportsPage() {
  const sp = useStaffPaths();
  const navigate = useNavigate();
  const project = useProjectContext();
  const { t } = usePrefs();
  const list = useStaffReports(project.id);
  const [filter, setFilter] = useState<'all' | 'draft' | 'shared'>('all');
  const [q, setQ] = useState('');
  const [generating, setGenerating] = useState(false);
  const isPm = useAuth().user?.role === 'pm';

  if (list.isError) return <ErrorState title="We couldn’t load the reports" onRetry={() => void list.refetch()} />;
  if (!list.data) return <LoadingState title="Loading reports" />;

  const items = list.data.items;
  const count = (shared: boolean) => items.filter((r) => isShared(r) === shared).length;
  const needle = q.trim().toLowerCase();
  const shown = items.filter(
    (r) => (filter === 'all' || isShared(r) === (filter === 'shared')) && (!needle || r.title.toLowerCase().includes(needle) || t(KIND_LABEL[r.kind]).toLowerCase().includes(needle)),
  );
  const tabs = [['all', 'All reports', items.length], ['draft', 'Drafts', count(false)], ['shared', 'Shared', count(true)]] as const;

  return (
    <section className="rep" aria-label={t('Reports')}>
      <div className="rep-head pm-tab-head">
        <div>
          <h2>{t('Reports')}</h2>
          {!isPm && <p>{t('Create, review and share project updates in one place.')}</p>}
        </div>
        <button type="button" className="btn" onClick={() => setGenerating(true)}>+ {t('Generate report')}</button>
      </div>

      <div className="pm-tab-card">
      <div className="req-filters rep-filters">
        <div className="rep-tabs" role="tablist" aria-label={t('Filter reports')}>
        {tabs.map(([f, label, n]) => (
          <button key={f} type="button" role="tab" aria-selected={filter === f} className={filter === f ? 'req-on' : undefined} onClick={() => setFilter(f)}>
            {t(label)} <span>{n}</span>
          </button>
        ))}
        </div>
        <input className="input rep-search" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Search reports…')} aria-label={t('Search reports')} />
      </div>

      {shown.length === 0 ? (
        <EmptyState
          title={items.length === 0 ? 'No reports yet' : 'No reports match'}
          text={items.length === 0 ? 'Generate a report to share progress with the team and the client.' : 'Try another filter or search.'}
        />
      ) : (
        <div className="rep-lib">
          <div className="rep-libh"><b>{t('Report library')}</b><span>{project.name}</span></div>
          <div className="rep-cols"><span>{t('Report')}</span><span>{t('Reporting period')}</span><span>{t('Created')}</span><span>{t('Status')}</span><span /></div>
          {shown.map((r) => (
            <div className="rep-row" key={r.id}>
              <div className="rep-name">
                <span className="rep-ico" aria-hidden="true">▤</span>
                <div>
                  <div className="rep-ttl">{r.title}</div>
                  <div className="rep-sub">{t(KIND_LABEL[r.kind])} · {t('Created by {name}', { name: r.prepared_by.name })}{r.from_client && ` · ${t('Client')}`}</div>
                </div>
              </div>
              <span>{periodText(r, t('Overall'))}</span>
              <span>{long(r.created_at)}</span>
              <span><StateBadge report={r} /></span>
              <Link className="rep-open" to={sp.projectReport(project.id, r.id)}>{t('Open report')} →</Link>
            </div>
          ))}
          <div className="rep-libf">
            <span>{t(shown.length === 1 ? '1 report' : '{n} reports', { n: shown.length })}</span>
            <span>{t('Drafts are visible to your team until shared.')}</span>
          </div>
        </div>
      )}
      </div>

      {generating && <ReportDialog projectId={project.id} projectName={project.name} side="team" internal={project.type !== 'external'} onClose={() => setGenerating(false)} onCreated={(r) => navigate(sp.projectReport(project.id, r.id))} />}
    </section>
  );
}

interface Form {
  kind: ReportKind;
  title: string;
  period_kind: PeriodKind;
  start: string;
  end: string;
  summary: string;
  filters: ReportFilters;
  prompt: string;
  client_data: boolean;
}

const MILESTONE_STATES = [['reached', 'Reached'], ['ahead', 'Ahead'], ['late', 'Late']] as const;
const REQUEST_STATUSES = [['pending', 'Pending'], ['in_review', 'In review'], ['approved', 'Accepted'], ['declined', 'Declined']] as const;

const toForm = (r?: StaffReport): Form => ({
  kind: r?.kind ?? 'tasks',
  title: r?.title ?? '',
  period_kind: r?.period_kind ?? 'custom',
  start: r?.period_start ?? today().slice(0, 8) + '01',
  end: r?.period_end ?? today(),
  summary: r?.summary ?? '',
  filters: r?.filters ?? {},
  prompt: r?.prompt ?? '',
  client_data: r?.client_data ?? true,
});

const toSettings = (f: Form, ai: boolean): ReportSettings => ({
  kind: f.kind,
  period_kind: f.period_kind,
  period_start: f.period_kind === 'overall' ? null : f.start,
  period_end: f.period_kind === 'custom' ? f.end : null,
  title: f.title.trim() || null,
  summary: ai && f.kind === 'other' ? null : f.summary.trim() || null,
  filters: f.kind === 'tasks' || f.kind === 'milestones' || f.kind === 'change_requests' ? cleanFilters(f.kind, f.filters) : {},
  ...(ai && f.kind === 'other' && { prompt: f.prompt.trim(), client_data: f.client_data }),
});

/** Only the filters of the chosen type, and only the ones that narrow anything. */
function cleanFilters(kind: ReportKind, x: ReportFilters): ReportFilters {
  const out: ReportFilters = {};
  if (kind === 'tasks') {
    if (x.status_ids?.length) out.status_ids = x.status_ids;
    if (x.assignee_ids?.length) out.assignee_ids = x.assignee_ids;
    if (x.unassigned) out.unassigned = true;
    if (x.sprint_id) out.sprint_id = x.sprint_id;
  } else if (kind === 'milestones') {
    if (x.milestone_states?.length) out.milestone_states = x.milestone_states;
  } else if (x.request_statuses?.length) out.request_statuses = x.request_statuses;
  return out;
}

const toggled = <T,>(list: T[] | undefined, v: T) => ((list ?? []).includes(v) ? (list ?? []).filter((x) => x !== v) : [...(list ?? []), v]);

/** Narrow the report: Task (status, assignee, sprint), Milestone (reached / ahead / late), Change request (status). */
function FilterFields({ projectId, side, f, set }: { projectId: string; side: ReportSide; f: Form; set: <K extends keyof Form>(k: K, v: Form[K]) => void }) {
  const { t } = usePrefs();
  const tasks = f.kind === 'tasks';
  // Clients cannot read the team's lists: theirs come from the portal, and sprints stay internal.
  const team = side === 'team';
  const options = useReportOptions(projectId, tasks && !team).data;
  const teamStatuses = useProjectStatuses(tasks && team ? projectId : undefined).data;
  const teamMembers = useProjectMembers(tasks && team ? projectId : undefined).data;
  const statuses = (team ? teamStatuses : options?.statuses) ?? [];
  const members = (team ? teamMembers?.map((m) => ({ id: m.user_id, name: m.name })) : options?.assignees) ?? [];
  const sprints = useReportSprints(projectId, tasks && team).data?.items ?? [];
  const patch = (p: Partial<ReportFilters>) => set('filters', { ...f.filters, ...p });
  if (f.kind !== 'tasks' && f.kind !== 'milestones' && f.kind !== 'change_requests') return null;
  return (
    <fieldset className="rep-filters-box">
      <legend>{t('Filters (optional)')}</legend>
      {tasks && (
        <>
          <div>
            <span className="rep-filter-label">{t('Status')}</span>
            <div className="rep-checks">
              {statuses.map((s) => (
                <label key={s.id}><input type="checkbox" checked={f.filters.status_ids?.includes(s.id) ?? false} onChange={() => patch({ status_ids: toggled(f.filters.status_ids, s.id) })} />{s.name}</label>
              ))}
            </div>
          </div>
          <div>
            <span className="rep-filter-label">{t('Assignee')}</span>
            <div className="rep-checks">
              {members.map((m) => (
                <label key={m.id}><input type="checkbox" checked={f.filters.assignee_ids?.includes(m.id) ?? false} onChange={() => patch({ assignee_ids: toggled(f.filters.assignee_ids, m.id) })} />{m.name}</label>
              ))}
              <label><input type="checkbox" checked={f.filters.unassigned ?? false} onChange={() => patch({ unassigned: !f.filters.unassigned })} />{t('Unassigned')}</label>
            </div>
          </div>
          {team && (
            <label>{t('Sprint')}
              <select value={f.filters.sprint_id ?? ''} onChange={(e) => patch({ sprint_id: e.target.value || null })}>
                <option value="">{t('All sprints')}</option>
                {sprints.map((s) => <option key={s.id} value={s.id}>{s.name || `Sprint ${s.number}`}</option>)}
              </select>
            </label>
          )}
        </>
      )}
      {f.kind === 'milestones' && (
        <div>
          <span className="rep-filter-label">{t('Status')}</span>
          <div className="rep-checks">
            {MILESTONE_STATES.map(([v, label]) => (
              <label key={v}><input type="checkbox" checked={f.filters.milestone_states?.includes(v) ?? false} onChange={() => patch({ milestone_states: toggled(f.filters.milestone_states, v) })} />{t(label)}</label>
            ))}
          </div>
        </div>
      )}
      {f.kind === 'change_requests' && (
        <div>
          <span className="rep-filter-label">{t('Status')}</span>
          <div className="rep-checks">
            {REQUEST_STATUSES.map(([v, label]) => (
              <label key={v}><input type="checkbox" checked={f.filters.request_statuses?.includes(v) ?? false} onChange={() => patch({ request_statuses: toggled(f.filters.request_statuses, v) })} />{t(label)}</label>
            ))}
          </div>
        </div>
      )}
    </fieldset>
  );
}

/** Generate report (and Edit report, which generates the data again): type, name, reporting period, optional summary. */
export function ReportDialog({ projectId, projectName, side, internal = false, report, onClose, onCreated }: { projectId: string; projectName: string; side: ReportSide; /** No client reads this project. */ internal?: boolean; report?: StaffReport; onClose: () => void; onCreated?: (r: StaffReport) => void }) {
  const { t, lang } = usePrefs();
  const toast = useToast();
  const create = useCreateReport(projectId, side);
  const update = useUpdateReport(projectId, report ?? ({ version: 1, id: '' } as ReportBrief), side);
  const [f, setF] = useState<Form>(() => ({ ...toForm(report), ...(internal && { client_data: false }) }));
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((x) => ({ ...x, [k]: v }));
  const pending = create.isPending || update.isPending;
  const [rewrite, setRewrite] = useState(!report?.ai);
  const available = useAiReports(projectId, side);
  // A report of free notes from before AI was set up stays one when it is edited.
  const ai = available && !(report?.kind === 'other' && !report.prompt);
  const written = ai && f.kind === 'other' && rewrite;

  const setKind = (kind: ReportKind) =>
    setF((x) => ({ ...x, kind, filters: {}, period_kind: kind === 'tasks' || kind === 'milestones' || kind === 'change_requests' ? 'custom' : 'overall' }));
  const periods: PeriodKind[] = f.kind === 'project_status' ? ['overall', 'weekly'] : f.kind === 'other' ? (written || report?.ai ? ['overall', 'weekly', 'custom'] : ['overall']) : ['custom'];
  const valid = (f.kind !== 'other' || (written ? f.prompt.trim() : f.title.trim() && f.summary.trim())) && (f.period_kind === 'overall' || (f.start && (f.period_kind === 'weekly' || (f.end && f.end >= f.start))));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const onError = (err: unknown) => {
      const problem = aiProblem(err);
      toast.error(problem ? t(problem) : describeApiError(err, t(report ? 'The report could not be saved.' : 'The report could not be created.')));
    };
    if (report) update.mutate({ ...toSettings(f, written), ...(written && { language: lang }) }, { onSuccess: () => { toast.success(t('Report saved')); onClose(); }, onError });
    else create.mutate({ ...toSettings(f, written), ...(written && { language: lang }) }, { onSuccess: (r) => onCreated?.(r), onError });
  };

  return (
    <div className="rep-modal-bg" onClick={(e) => !pending && e.target === e.currentTarget && onClose()}>
      <form className="rep-modal" role="dialog" aria-label={t(report ? 'Edit report' : 'Generate report')} onSubmit={submit}>
        <button type="button" className="rep-x" disabled={pending} onClick={onClose} aria-label={t('Close')}>×</button>
        <h2>{t(report ? 'Edit report' : 'Generate report')}</h2>
        <p>{t(side === 'client' ? 'Create a report from your project data, then send it to the project team.' : 'Create a report from the project updates shared with you.')}</p>
        <div className="rep-projbox"><span>{t('Project')}</span><b>{projectName}</b></div>
        <div className="rep-stack">
          <fieldset className="rep-types">
            <legend>{t('Report type')}</legend>
            {KINDS.map((k) => (
              <label key={k} className="rep-type">
                <input type="radio" name="report-type" checked={f.kind === k} onChange={() => setKind(k)} />
                <span><b>{t((k === 'other' && ai ? AI_CHOICE : KIND_CHOICE[k])[0])}</b><small>{t((k === 'other' && ai ? AI_CHOICE : KIND_CHOICE[k])[1])}</small></span>
              </label>
            ))}
          </fieldset>
          {report?.ai && f.kind === 'other' && <label className="rep-check"><input type="checkbox" checked={rewrite} onChange={(e) => setRewrite(e.target.checked)} /><span>{t('Let the AI write the text again. This replaces the current text.')}</span></label>}
          {written && (
            <label>{t('What should the report contain?')}
              <textarea rows={4} required maxLength={4000} value={f.prompt} onChange={(e) => set('prompt', e.target.value)} placeholder={t('For example: Which milestones are at risk, and what has to happen next?')} />
              <small className="rep-hint">{t('AI can make mistakes. Check the report before you send it.')}</small>
            </label>
          )}
          {written && side === 'team' && !internal && (
            <label className="rep-check">
              <input type="checkbox" checked={f.client_data} onChange={(e) => set('client_data', e.target.checked)} />
              <span>{t('Use only data the client may see')}<small className="rep-hint">{t('Without this, the report can contain internal information and cannot be shared with the client.')}</small></span>
            </label>
          )}
          <label>{f.kind === 'other' && !ai ? t('Report name') : `${t('Report name')} (${t('optional')})`}
            <input value={f.title} maxLength={200} onChange={(e) => set('title', e.target.value)} placeholder={t(KIND_LABEL[f.kind])} />
          </label>
        </div>
        <PeriodFields value={f} periods={periods} onChange={(period) => setF((current) => ({ ...current, ...period }))} />
        <FilterFields projectId={projectId} side={side} f={f} set={set} />
        {!written && <label>{f.kind === 'other' && !ai ? t('Summary') : t('Summary (optional)')}
          <textarea rows={3} value={f.summary} onChange={(e) => set('summary', e.target.value)} placeholder={t('Add a short note for this report...')} />
        </label>}
        <div className="rep-mact">
          <button type="button" className="rep-link" disabled={pending} onClick={onClose}>{t('Cancel')}</button>
          <button type="submit" className="btn" disabled={pending || !valid}>
            {pending ? t(written ? 'AI is writing the report…' : report ? 'Saving…' : 'Generating…') : t(report ? 'Save report' : 'Generate report')}
          </button>
        </div>
      </form>
    </div>
  );
}

/** Send report: pick who can view it inside the app. `unavailable`: roles nobody can receive it for. */
function SendPanel({ projectId, side, report, unavailable, onClose }: { projectId: string; side: ReportSide; report: StaffReport; unavailable: Audience[]; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const share = useShareReport(projectId, report, side);
  const [picked, setPicked] = useState<Audience[]>(report.shared_with);
  const options = AUDIENCES[side].filter((a) => !unavailable.includes(a) || report.shared_with.includes(a));
  const toggle = (a: Audience) => setPicked((p) => (p.includes(a) ? p.filter((x) => x !== a) : [...p, a]));

  const send = () =>
    share.mutate(picked, {
      onSuccess: () => {
        toast.success(t(picked.length ? 'Report shared.' : 'Sharing stopped.'));
        onClose();
      },
      onError: (err) => toast.error(describeApiError(err, t('The report could not be shared.'))),
    });

  return (
    <div className="rep-send" role="group" aria-label={t('Send report')}>
      <b>{t('Who can view this report?')}</b>
      <div className="rep-aud">
        {options.map((a) => (
          <label key={a}><input type="checkbox" checked={picked.includes(a)} onChange={() => toggle(a)} />{t(AUDIENCE_LABEL[a])}</label>
        ))}
      </div>
      {side === 'client' && options.length < AUDIENCES.client.length && <span className="rep-tnote">{t('Roles nobody has on this project are not listed.')}</span>}
      <div className="rep-mact">
        <button type="button" className="rep-link" disabled={share.isPending} onClick={onClose}>{t('Cancel')}</button>
        <button type="button" className="btn" disabled={share.isPending || (!picked.length && !isShared(report))} onClick={send}>{t(picked.length || !isShared(report) ? 'Send report' : 'Stop sharing')}</button>
      </div>
    </div>
  );
}

/** Colour for a status slice: the design's named states, otherwise its category. */
const sliceColor = (label: string, category: string | null) => NAME_COLOR[label.toLowerCase()] ?? SLICE_COLOR[category ?? 'todo'] ?? '#868a9e';

const STATUS_CLASS: Record<string, string> = { Done: 'g', Completed: 'g', Blocked: 'r', Late: 'r', Declined: 'r', 'Code review': 'v', Testing: 'o', 'In progress': 'b', 'In review': 'b' };

/** One report as the team and the client will read it, with Download / Send / Edit for the PM. */
export function ProjectReportPage() {
  const sp = useStaffPaths();
  const project = useProjectContext();
  return <ReportPreview projectId={project.id} projectName={project.name} side="team" backTo={sp.projectReports(project.id)} unavailable={project.type === 'external' ? [] : ['client']} />;
}

/** The preview both sides use: a PM for the team's reports, a client for their own. */
export function ReportPreview({ projectId, projectName, side, backTo, unavailable }: { projectId: string; projectName: string; side: ReportSide; backTo: string; unavailable: Audience[] }) {
  const { reportId } = useParams();
  const navigate = useNavigate();
  const { t } = usePrefs();
  const toast = useToast();
  const query = useStaffReport(projectId, reportId, side);
  const [editing, setEditing] = useState(false);
  const [sending, setSending] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const remove = useDeleteReport(projectId, query.data ?? ({ id: '' } as ReportBrief), side);

  if (query.isError) {
    const status = query.error instanceof ApiError ? query.error.status : 0;
    const back = <Link className="btn secondary" to={backTo}>{t('Back to reports')}</Link>;
    if (status === 403) return <EmptyState title="Access denied" text="You do not have access to this report." action={back} />;
    if (status === 404 || status === 422) return <EmptyState title="Report not found" text="This report does not exist or is no longer available." action={back} />;
    return <ErrorState title="We couldn’t load this report" onRetry={() => void query.refetch()} />;
  }
  if (!query.data) return query.fetchStatus === 'fetching' ? <LoadingState title="Loading report" /> : <EmptyState title="Report not found" action={<Link className="btn secondary" to={backTo}>{t('Back to reports')}</Link>} />;
  const r = query.data;
  const c = r.content;
  const total = c.distribution.reduce((n, d) => n + d.count, 0);

  const onDownload = () => {
    setDownloading(true);
    downloadStaffReportPdf(projectId, r, side)
      .catch((err) => toast.error(describeApiError(err, t('The report could not be downloaded.'))))
      .finally(() => setDownloading(false));
  };

  return (
    <section className="rep" aria-label={t('Report preview')}>
      <Link className="rep-back" to={backTo}>← {t('All reports')}</Link>
      <div className="rep-head">
        <h2>{t('Report preview')}</h2>
        <div className="rep-acts">
          <button type="button" className="btn secondary" disabled={downloading} onClick={onDownload}>{t('Download report')}</button>
          {/* A report a client sent stays theirs: the team reads and downloads it. */}
          {(side === 'client' || !r.from_client) && (
            <>
              <button type="button" className="btn" onClick={() => setSending((v) => !v)}>{t('Send report')}</button>
              <button type="button" className="btn secondary" disabled={isShared(r)} title={isShared(r) ? t('Stop sharing to edit this report.') : undefined} onClick={() => setEditing(true)}>{t('Edit report')}</button>
            </>
          )}
          {side === 'client' && <button type="button" className="btn secondary" onClick={() => setDeleting(true)}>{t('Delete')}</button>}
        </div>
      </div>

      {deleting && (
        <div className="form-alert" role="alertdialog" aria-label={t('Delete report?')}>
          {t(isShared(r) ? 'Delete this report? The people you sent it to can no longer open it.' : 'Delete this report?')}{' '}
          <button type="button" className="btn secondary" disabled={remove.isPending} onClick={() => setDeleting(false)}>{t('Keep')}</button>{' '}
          <button type="button" className="btn" disabled={remove.isPending} onClick={() => remove.mutate(undefined, {
            onSuccess: () => { toast.success(t('Report deleted')); navigate(backTo); },
            onError: (err) => toast.error(describeApiError(err, t('The report could not be deleted.'))),
          })}>{t('Delete')}</button>
        </div>
      )}
      {sending && <SendPanel projectId={projectId} side={side} report={r} unavailable={r.client_data ? unavailable : [...unavailable, 'client']} onClose={() => setSending(false)} />}
      {editing && <ReportDialog projectId={projectId} projectName={projectName} side={side} internal={unavailable.includes('client')} report={r} onClose={() => setEditing(false)} />}

      <article className="rep-paper">
        <div className="rep-eyebrow">{projectName.toUpperCase()}</div>
        <h3>{r.title}</h3>
        <div className="rep-facts">
          <div><span>{t('Reporting period')}</span>{periodText(r, t('Overall'))}</div>
          <div><span>{t('Prepared by')}</span>{r.prepared_by.name}</div>
          <div><span>{t('Project')}</span>{projectName}</div>
          {c.facts.map((x) => <div key={x.key}><span>{t(x.label)}</span>{x.value}</div>)}
        </div>

        {c.kpis.length > 0 && (
          <>
            <h4>{t(r.kind === 'tasks' ? 'Task overview' : 'Overview')}</h4>
            <div className="rep-stats">
              {c.kpis.map((k, i) => (
                <div key={k.key}><b className={i === 1 ? 'g' : i === c.kpis.length - 1 && k.value.endsWith('%') ? 'bl' : undefined}>{k.value}</b><span>{t(k.label)}</span></div>
              ))}
            </div>
          </>
        )}

        {total > 0 && (
          <>
            <div className="rep-dist" role="img" aria-label={t('{n} items by status', { n: total })}>
              {c.distribution.filter((d) => d.count > 0).map((d) => <i key={d.label} style={{ flex: d.count, background: sliceColor(d.label, d.category) }} />)}
            </div>
            <ul className="rep-legend">
              {c.distribution.filter((d) => d.count > 0).map((d) => (
                <li key={d.label}><i style={{ background: sliceColor(d.label, d.category) }} />{t(d.label)} {d.count}</li>
              ))}
            </ul>
          </>
        )}

        {r.summary && (<><h4>{t('Summary')}</h4><p>{r.summary}</p></>)}

        <ReportSections sections={c.sections ?? []} />
        <WrittenSections sections={c.written ?? []} />

        {c.tables.map((tb) => (
          <div key={tb.key} className="rep-table">
            <h4>{t(tb.heading)}</h4>
            <div className="rep-tscroll">
              <table>
                <thead><tr>{tb.columns.map((col) => <th key={col}>{t(col)}</th>)}</tr></thead>
                <tbody>
                  {tb.rows.slice(0, 10).map((row, i) => (
                    <tr key={i}>
                      {row.map((cell, j) => {
                        const statusCol = tb.columns[j] === 'Status';
                        return <td key={j} className={statusCol ? `rep-st ${STATUS_CLASS[cell] ?? ''}` : j === 0 ? 'rep-first' : undefined}>{/^\d{4}-\d{2}-\d{2}$/.test(cell) ? long(cell) : cell}</td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="rep-tnote">
              {t('Showing {n} of {total} · Preview sample', { n: Math.min(10, tb.rows.length), total: tb.total_rows })}
            </p>
          </div>
        ))}
        {!r.summary && c.kpis.length === 0 && c.tables.length === 0 && (c.sections ?? []).length === 0 && !c.written?.length && <p>{t('This report has no content.')}</p>}

        <div className="rep-foot">
          <span>Borek Flow · {projectName}</span>
          <span>{isShared(r) ? `${t('Shared')} ${r.shared_at ? long(r.shared_at) : ''}` : t('Report preview')}</span>
        </div>
      </article>
    </section>
  );
}
