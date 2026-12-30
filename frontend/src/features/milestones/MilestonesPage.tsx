import { useEffect, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { parseApiError } from '@/features/projects/projectsApi';
import { useProjectContext } from '@/features/projects/ProjectLayout';
import { formatDate } from '@/features/projects/projectUi';
import { ManagePhases } from '@/features/projects/ManagePhases';
import { useProjectMembers } from '@/features/tasks/tasksApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useCreateMilestone, useDeleteMilestone, useRoadmap, useUpdateMilestone, type Milestone, type MilestonePatch, type Roadmap } from './milestonesApi';
import { ScopeChange, useScopeLock } from './ScopeChange';
import './milestones.css';

const DAY = 86_400_000;
const day = (iso: string) => Date.parse(`${iso}T00:00:00Z`) / DAY;
const iso = (d: number) => new Date(d * DAY).toISOString().slice(0, 10);
const short = (s: string) => formatDate(s).replace(/ \d{4}$/, '');

const PHASE_LABEL = { not_started: 'Not started', in_progress: 'In progress', completed: 'Completed' } as const;

/** Milestones tab (Figma "Milestones"): phases as bars on a timeline, milestones as diamonds, today as a line. */
export function MilestonesPage() {
  const project = useProjectContext();
  const { user } = useAuth();
  const { t } = usePrefs();
  const roadmap = useRoadmap(project.id);
  const [creating, setCreating] = useState(false);
  const [phases, setPhases] = useState(false);
  // ?milestone=<id> (Project Roadmap) opens that one.
  const [params] = useSearchParams();
  const [editing, setEditing] = useState(params.get('milestone'));
  // Mirrors the backend: everyone on the project reads the roadmap; only project leads change it.
  const isPm = user?.role === 'pm';

  if (roadmap.isPending) return <LoadingState title={t('Loading roadmap')} text={t('Fetching phases and milestones.')} />;
  if (roadmap.isError) return <ErrorState title={t('We couldn’t load the roadmap')} text={t('Check your connection and try again.')} onRetry={() => void roadmap.refetch()} />;
  const r = roadmap.data;

  return (
    <section aria-label={t('Milestones')}>
      <header className="ms-head pm-tab-head">
        <h2>{t('Milestones')}</h2>
        {isPm && (
          <div className="ms-actions">
            <button type="button" className="btn" onClick={() => setPhases(true)}>{t('Manage phases')}</button>
            <button type="button" className="btn primary" onClick={() => setCreating(true)}>{t('Create milestone')}</button>
          </div>
        )}
      </header>
      <div className="ms">
        <div className="pm-tab-bar">
          <h3>{t('Project roadmap')}</h3>
          {r.range_start && r.range_end && <span>{short(r.range_start)}–{formatDate(r.range_end)}</span>}
        </div>
        <RoadmapChart
          r={r}
          onOpen={isPm ? setEditing : undefined}
          note={t('Phase bars show duration. Diamonds mark milestone due dates. Progress comes from linked tasks.')}
        />
      </div>
      {phases && <ManagePhases projectId={project.id} onClose={() => setPhases(false)} />}
      {creating && <MilestoneDialog projectId={project.id} r={r} onClose={() => setCreating(false)} />}
      {isPm && editing && allMilestones(r).some((m) => m.id === editing) && (
        <MilestoneDialog key={editing} projectId={project.id} r={r} milestone={allMilestones(r).find((m) => m.id === editing)} onClose={() => setEditing(null)} />
      )}
    </section>
  );
}

/**
 * Progress bar, timeline, legend and note: the whole roadmap picture. The client's Milestones tab renders this same
 * component read-only (no `onOpen` edit, `openLabel` for the milestone button), so the two views stay in sync.
 */
export function RoadmapChart({ r, onOpen, openLabel, note }: { r: Roadmap; onOpen?: (id: string) => void; openLabel?: string; note?: string }) {
  const { t } = usePrefs();
  return (
    <>
      <ProjectProgress r={r} />
      <Timeline r={r} onOpen={onOpen} openLabel={openLabel} />
      <ul className="ms-legend">
        <li><i className="key blue" />{t('Completed share')}</li>
        <li><i className="key" />{t('Remaining work')}</li>
        <li><i className="key blue dia" />{t('Milestone reached')}</li>
        <li><i className="key dia" />{t('Milestone ahead')}</li>
        <li><i className="key line" />{t('Today')}</li>
      </ul>
      {note && <p className="ms-note">{note}</p>}
    </>
  );
}

/** A milestone is complete when marked done or when all its linked tasks are done (progress 100). */
const isDone = (m: Milestone) => m.done || m.progress === 100;

/** Actual progress (from milestone progress) against the share of the project timeline that has elapsed. */
export function ProjectProgress({ r }: { r: Roadmap }) {
  const { t } = usePrefs();
  const ms = allMilestones(r).sort((a, b) => day(a.due_date) - day(b.due_date));
  if (!ms.length || !r.range_start || !r.range_end) return null;
  // Planned: share of the project timeline elapsed today.
  const length = Math.max(day(r.range_end) - day(r.range_start), 1);
  const planned = Math.round(100 * Math.min(Math.max((day(r.today) - day(r.range_start)) / length, 0), 1));
  // Actual: the server's overall progress, one rule for every screen (the same number the client sees).
  const actual = r.overall_progress;
  const gap = actual == null ? null : actual - planned;
  const verdict = gap == null ? '' : gap >= 0 ? t('On track') : t('Behind plan');
  return (
    <div className="ms-progress">
      <div className="ms-progress-top">
      <strong>{t('Project progress')} {actual == null ? '—' : `${actual}%`}</strong>
        <span className={gap != null && gap < 0 ? 'late' : undefined}>{t('Planned by today')} {planned}%{verdict ? ` · ${verdict}` : ''}</span>
      </div>
      <div className="ms-progress-bar" role="img" aria-label={`${t('Project progress')} ${actual == null ? '—' : `${actual}%`}, ${t('Planned by today')} ${planned}%`}>
        <i style={{ width: `${actual ?? 0}%` }} />
        <b style={{ left: `${planned}%` }} />
      </div>
    </div>
  );
}

const allMilestones = (r: Roadmap): Milestone[] => [...r.phases.flatMap((p) => p.milestones), ...r.unphased_milestones];

/**
 * Phases and milestones on one project timeline, with no horizontal scroll: every phase and milestone is its own row
 * (names wrap in a left column, dates and bars sit on a fluid track), so labels can never collide. On narrow containers
 * the name stacks above its track.
 */
export function Timeline({ r, onOpen, openLabel }: { r: Roadmap; onOpen?: (id: string) => void; openLabel?: string }) {
  const { t } = usePrefs();
  const all = [...r.phases.flatMap((p) => [p.start_date, p.end_date, ...p.milestones.map((m) => m.due_date)]), ...r.unphased_milestones.map((m) => m.due_date), r.today];
  if (r.phases.length === 0 && r.unphased_milestones.length === 0) {
    return <p className="ms-empty">{onOpen && !openLabel ? t('No phases or milestones yet. Create a milestone to start the roadmap.') : t('No phases or milestones yet.')}</p>;
  }
  const start = Math.min(...all.map(day), r.range_start ? day(r.range_start) : Infinity);
  const end = Math.max(...all.map(day), r.range_end ? day(r.range_end) : -Infinity);
  const span = Math.max(end - start, 1);
  const fraction = (d: string) => (day(d) - start) / span;
  const pos = (d: string) => `${fraction(d) * 100}%`;
  const ticks = Array.from({ length: 5 }, (_, i) => iso(start + (span * i) / 4));
  const todayEdge = fraction(r.today) > 0.85 ? ' end' : fraction(r.today) < 0.1 ? ' begin' : '';

  const groups: { key: string; ms: Milestone[]; phase?: (typeof r.phases)[number] }[] = [
    ...r.phases.map((p) => ({ key: p.id, ms: p.milestones, phase: p })),
    ...(r.unphased_milestones.length > 0 ? [{ key: 'other', ms: r.unphased_milestones }] : []),
  ];

  /** Grid lines and the red today line, drawn in every track so they read as one continuous line. */
  const guides = (
    <>
      {ticks.map((d, i) => <i className="ms-grid" key={d} style={{ left: `${(i / 4) * 100}%` }} />)}
      <i className="ms-today" style={{ left: pos(r.today) }} />
    </>
  );

  return (
    <div className="ms-chart">
      <div className="ms-axis">
        <div className="ms-axis-gap" />
        <div className="ms-dates">
          {ticks.map((d, i) => (
            <span key={d} className={`tick t${i}`} style={{ left: `${(i / 4) * 100}%` }}>{short(d)}</span>
          ))}
          <span className={`ms-today-label${todayEdge}`} style={{ left: pos(r.today) }}>{t('Today')} · {short(r.today)}</span>
        </div>
      </div>
      {groups.map((g) => {
        const p = g.phase;
        const share = p ? Math.round(p.status === 'completed' ? 100 : p.progress ?? 0) : 0;
        const range = p ? `${short(p.start_date)}–${short(p.end_date)}` : '';
        return (
          <section className="ms-group" key={g.key}>
            <div className="ms-grow ms-phase">
              <div className="ms-gname">
                <strong>{p ? p.name : t('Other milestones')}</strong>
                <span>{p ? `${p.is_late ? t('Running late') : t(PHASE_LABEL[p.status])} · ${range}` : t('Not in a phase')}</span>
              </div>
              <div className="ms-gtrack">
                {guides}
                {p && (
                  <div className="ms-bar" role="img" title={`${p.name}: ${range} · ${t('Completed share')} ${share}%`} aria-label={`${p.name}, ${range}, ${t('Completed share')} ${share}%`} style={{ left: pos(p.start_date), width: `calc(${pos(p.end_date)} - ${pos(p.start_date)})` }}>
                    <i style={{ width: `${share}%` }} />
                  </div>
                )}
              </div>
            </div>
            {g.ms.map((m) => {
              const done = isDone(m);
              const late = !done && m.state === 'late';
              const status = done ? t('Completed') : late ? t('Running late') : m.progress != null ? `${m.progress}%` : '';
              const label = <><strong>{m.name}</strong><span className={late ? 'late' : undefined}>{short(m.due_date)}{status ? ` · ${status}` : ''}</span></>;
              return (
                <div className="ms-grow ms-mrow" key={m.id}>
                  <div className="ms-gname">
                    {onOpen ? <button type="button" className="ms-mark" aria-label={t(openLabel ?? 'Edit milestone {name}', { name: m.name })} onClick={() => onOpen(m.id)}>{label}</button> : label}
                  </div>
                  <div className="ms-gtrack">
                    {guides}
                    <span className={`ms-diamond${done ? ' reached' : late ? ' late' : ''}`} style={{ left: pos(m.due_date) }} title={`${m.name} · ${short(m.due_date)}`} />
                  </div>
                </div>
              );
            })}
          </section>
        );
      })}
    </div>
  );
}

/** Figma "New milestone": title, phase, status, due date, owner, deliverable, client visibility. With `milestone` it edits that milestone and can delete it. The backend keeps a single due date per milestone. */
function MilestoneDialog({ projectId, r, milestone, onClose }: { projectId: string; r: Roadmap; milestone?: Milestone; onClose: () => void }) {
  const { t } = usePrefs();
  const create = useCreateMilestone(projectId);
  const update = useUpdateMilestone(projectId);
  const remove = useDeleteMilestone(projectId);
  const members = useProjectMembers(projectId);
  const [form, setForm] = useState({
    name: milestone?.name ?? '',
    phase_id: milestone?.phase_id ?? '',
    status: milestone?.at_risk ? 'at_risk' : 'planned',
    due_date: milestone?.due_date ?? '',
    owner_id: milestone?.owner?.id ?? '',
    deliverable: milestone?.deliverable ?? '',
    client_visible: milestone?.client_visible ?? true,
    done: milestone?.done ?? false,
  });
  const lock = useScopeLock(projectId);
  const [requestId, setRequestId] = useState('');
  /** The fields the offer fixed, until the change request behind the change is picked. */
  const fixed = lock.locked && !requestId;
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState('');
  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) => setForm((f) => ({ ...f, [k]: v }));
  const busy = create.isPending || update.isPending || remove.isPending;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!form.name.trim() || !form.due_date) return setError(t('Enter a title and a date.'));
    const body = { name: form.name.trim(), due_date: form.due_date, phase_id: form.phase_id || null, owner_id: form.owner_id || null, at_risk: form.status === 'at_risk', client_visible: form.client_visible, deliverable: form.deliverable.trim() || null, ...(requestId && { change_request_id: requestId }) };
    const handlers = { onSuccess: onClose, onError: (err: unknown) => setError(parseApiError(err).message) };
    if (!milestone) return create.mutate(body, handlers);
    // Only what changed goes to the server.
    const patch: MilestonePatch = {};
    if (body.name !== milestone.name) patch.name = body.name;
    if (body.due_date !== milestone.due_date) patch.due_date = body.due_date;
    if (body.phase_id !== milestone.phase_id) patch.phase_id = body.phase_id;
    if (body.owner_id !== (milestone.owner?.id ?? null)) patch.owner_id = body.owner_id;
    if (body.deliverable !== milestone.deliverable) patch.deliverable = body.deliverable;
    if (body.at_risk !== milestone.at_risk) patch.at_risk = body.at_risk;
    if (body.client_visible !== milestone.client_visible) patch.client_visible = body.client_visible;
    if (form.done !== milestone.done) patch.done = form.done;
    if (!Object.keys(patch).length) return onClose();
    if (requestId) patch.change_request_id = requestId;
    update.mutate({ milestone, patch }, handlers);
  };

  return (
    <div className="ms-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <form className="ms-dialog" role="dialog" aria-modal="true" aria-labelledby="ms-new" onSubmit={submit} noValidate>
        <header><h3 id="ms-new">{t(milestone ? 'Edit milestone' : 'New milestone')}</h3><button type="button" aria-label={t('Close')} onClick={onClose}>×</button></header>
        {error && <div className="form-alert" role="alert">{error}</div>}
        <ScopeChange lock={lock} value={requestId} onChange={setRequestId} />
        <div className="field"><label htmlFor="ms-title">{t('Title')}</label><input id="ms-title" className="input" disabled={fixed} autoFocus placeholder={t('Enter milestone name')} value={form.name} onChange={(e) => set('name', e.target.value)} /></div>
        <div className="ms-two">
          <div className="field"><label htmlFor="ms-phase">{t('Phase')}</label>
            <select id="ms-phase" className="input" disabled={fixed} value={form.phase_id} onChange={(e) => set('phase_id', e.target.value)}>
              <option value="">{t('No phase')}</option>
              {r.phases.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select></div>
          <div className="field"><label htmlFor="ms-status">{t('Status')}</label>
            <select id="ms-status" className="input" value={form.status} onChange={(e) => set('status', e.target.value)}>
              <option value="planned">{t('Planned')}</option>
              <option value="at_risk">{t('At risk')}</option>
            </select></div>
          <div className="field"><label htmlFor="ms-due">{t('Due date')}</label><input id="ms-due" type="date" className="input" disabled={fixed} value={form.due_date} onChange={(e) => set('due_date', e.target.value)} /></div>
          <div className="field"><label htmlFor="ms-owner">{t('Owner')}</label>
            <select id="ms-owner" className="input" value={form.owner_id} onChange={(e) => set('owner_id', e.target.value)}>
              <option value="">{t('Unassigned')}</option>
              {(members.data ?? []).map((m) => <option key={m.user_id} value={m.user_id}>{m.name}</option>)}
            </select></div>
        </div>
        <div className="field"><label htmlFor="ms-deliverable">{t('Deliverable')}</label><textarea id="ms-deliverable" className="input ms-text" disabled={fixed} rows={3} placeholder={t('What is handed over when the milestone is reached')} value={form.deliverable} onChange={(e) => set('deliverable', e.target.value)} /></div>
        <label className="ms-check"><input type="checkbox" checked={form.client_visible} onChange={(e) => set('client_visible', e.target.checked)} />{t('Visible to the client')}</label>
        {milestone && <label className="ms-check"><input type="checkbox" checked={form.done} onChange={(e) => set('done', e.target.checked)} />{t('Milestone reached')}</label>}
        {confirming && milestone && (
          <div className="form-alert" role="alertdialog" aria-label={t('Delete milestone?')}>
            {t('Delete this milestone? Its tasks lose the link.')}{' '}
            <button type="button" className="btn secondary" disabled={busy} onClick={() => setConfirming(false)}>{t('Keep')}</button>{' '}
            <button type="button" className="btn" disabled={busy} onClick={() => remove.mutate({ id: milestone.id, changeRequestId: requestId }, { onSuccess: onClose, onError: (err) => setError(parseApiError(err).message) })}>{t('Delete')}</button>
          </div>
        )}
        <footer>
          {milestone && !fixed && !confirming && <button type="button" className="btn secondary" style={{ marginRight: 'auto' }} disabled={busy} onClick={() => setConfirming(true)}>{t('Delete milestone')}</button>}
          <button type="button" className="btn secondary" onClick={onClose}>{t('Cancel')}</button>
          <button type="submit" className="btn" disabled={busy || (!milestone && fixed)}>{t(milestone ? (update.isPending ? 'Saving…' : 'Save') : create.isPending ? 'Creating…' : 'Create')}</button>
        </footer>
      </form>
    </div>
  );
}
