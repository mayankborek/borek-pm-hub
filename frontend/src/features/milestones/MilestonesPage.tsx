import { useEffect, useState, type FormEvent } from 'react';
import { useAuth } from '@/features/auth/AuthContext';
import { parseApiError } from '@/features/projects/projectsApi';
import { useProjectContext } from '@/features/projects/ProjectLayout';
import { formatDate } from '@/features/projects/projectUi';
import { ManagePhases } from '@/features/projects/ManagePhases';
import { useProjectMembers } from '@/features/tasks/tasksApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useCreateMilestone, useDeleteMilestone, useRoadmap, useUpdateMilestone, type Milestone, type MilestonePatch, type Roadmap } from './milestonesApi';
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
  const [editing, setEditing] = useState<string | null>(null);
  // Mirrors the backend: everyone on the project reads the roadmap; only project leads change it.
  const isPm = user?.role === 'pm';

  if (roadmap.isPending) return <LoadingState title={t('Loading roadmap')} text={t('Fetching phases and milestones.')} />;
  if (roadmap.isError) return <ErrorState title={t('We couldn’t load the roadmap')} text={t('Check your connection and try again.')} onRetry={() => void roadmap.refetch()} />;
  const r = roadmap.data;

  return (
    <section className="ms" aria-label={t('Project roadmap')}>
      <header className="ms-head">
        <div>
          <h2>{t('Project roadmap')}</h2>
          <p>{t('Project phases and delivery milestones')}{r.range_start && r.range_end ? ` · ${short(r.range_start)}–${formatDate(r.range_end)}` : ''}</p>
        </div>
        {isPm && (
          <div className="ms-actions">
            <button type="button" className="btn" onClick={() => setPhases(true)}>{t('Manage phases')}</button>
            <button type="button" className="btn primary" onClick={() => setCreating(true)}>{t('Create milestone')}</button>
          </div>
        )}
      </header>
      <Timeline r={r} onOpen={isPm ? setEditing : undefined} />
      <ul className="ms-legend">
        <li><i className="key blue" />{t('Completed share')}</li>
        <li><i className="key" />{t('Remaining work')}</li>
        <li><i className="key blue dia" />{t('Milestone reached')}</li>
        <li><i className="key dia" />{t('Milestone ahead')}</li>
        <li><i className="key line" />{t('Today')}</li>
      </ul>
      <p className="ms-note">{t('Phase bars show duration. Diamonds mark milestone due dates. Progress comes from linked tasks.')}</p>
      {phases && <ManagePhases projectId={project.id} onClose={() => setPhases(false)} />}
      {creating && <MilestoneDialog projectId={project.id} r={r} onClose={() => setCreating(false)} />}
      {editing && allMilestones(r).some((m) => m.id === editing) && (
        <MilestoneDialog key={editing} projectId={project.id} r={r} milestone={allMilestones(r).find((m) => m.id === editing)} onClose={() => setEditing(null)} />
      )}
    </section>
  );
}

const allMilestones = (r: Roadmap): Milestone[] => [...r.phases.flatMap((p) => p.milestones), ...r.unphased_milestones];

function Timeline({ r, onOpen }: { r: Roadmap; onOpen?: (id: string) => void }) {
  const { t } = usePrefs();
  const all = [...r.phases.flatMap((p) => [p.start_date, p.end_date, ...p.milestones.map((m) => m.due_date)]), ...r.unphased_milestones.map((m) => m.due_date), r.today];
  if (r.phases.length === 0 && r.unphased_milestones.length === 0) {
    return <p className="ms-empty">{onOpen ? t('No phases or milestones yet. Create a milestone to start the roadmap.') : t('No phases or milestones yet.')}</p>;
  }
  const start = Math.min(...all.map(day), r.range_start ? day(r.range_start) : Infinity);
  const end = Math.max(...all.map(day), r.range_end ? day(r.range_end) : -Infinity);
  const span = Math.max(end - start, 1);
  const pos = (d: string) => `${((day(d) - start) / span) * 100}%`;
  const ticks = Array.from({ length: 5 }, (_, i) => iso(start + (span * i) / 4));

  const rows = r.phases.length + (r.unphased_milestones.length > 0 ? 1 : 0);
  const fraction = (d: string) => (day(d) - start) / span;

  const diamond = (m: Milestone) => {
    const cls = m.state === 'late' ? ' late' : m.done ? ' reached' : '';
    return (
      <button type="button" className="ms-mark" key={m.id} style={{ left: pos(m.due_date) }} aria-label={onOpen ? t('Edit milestone {name}', { name: m.name }) : m.name} disabled={!onOpen} onClick={() => onOpen?.(m.id)}>
        <span className={`ms-diamond${cls}`} />
        <span className={`ms-name${fraction(m.due_date) > 0.8 ? ' flip' : ''}`}>
          <strong>{m.name}</strong>
          <span className={m.state === 'late' ? 'late' : undefined}>{short(m.due_date)}{m.state === 'late' ? ` · ${t('Running late')}` : ''}</span>
        </span>
      </button>
    );
  };

  return (
    <div className="ms-scroll">
      <div className="ms-chart" style={{ ['--ms-rows' as string]: rows }}>
        <div className="ms-axis">
          <div />
          <div className="ms-dates">
            {ticks.map((d, i) => (
              <span key={d} className={i === 0 ? 'first' : undefined} style={{ left: `${(i / 4) * 100}%` }}>{short(d)}</span>
            ))}
            <span className="ms-today-label" style={{ left: pos(r.today) }}>{t('Today')} · {short(r.today)}</span>
          </div>
        </div>
        <div className="ms-body">
          <ul className="ms-names">
            {r.phases.map((p) => (
              <li key={p.id}><strong>{p.name}</strong><span>{p.is_late ? t('Running late') : t(PHASE_LABEL[p.status])}</span></li>
            ))}
            {r.unphased_milestones.length > 0 && <li><strong>{t('Other milestones')}</strong><span>{t('Not in a phase')}</span></li>}
          </ul>
          <div className="ms-track">
            {ticks.map((d, i) => <div className="ms-grid" key={d} style={{ left: `${(i / 4) * 100}%` }} />)}
            <div className="ms-today" style={{ left: pos(r.today) }} />
            {r.phases.map((p, i) => {
              const share = Math.round(p.status === 'completed' ? 100 : p.progress ?? 0);
              const range = `${short(p.start_date)}–${short(p.end_date)}`;
              return (
                <div className="ms-row" key={p.id} style={{ ['--r' as string]: i }}>
                  <div className="ms-bar" role="img" title={`${p.name}: ${range} · ${t('Completed share')} ${share}%`} aria-label={`${p.name}, ${range}, ${t('Completed share')} ${share}%`} style={{ left: pos(p.start_date), width: `calc(${pos(p.end_date)} - ${pos(p.start_date)})` }}>
                    <i style={{ width: `${share}%` }} />
                  </div>
                  {p.milestones.map(diamond)}
                </div>
              );
            })}
            {r.unphased_milestones.length > 0 && (
              <div className="ms-row" style={{ ['--r' as string]: r.phases.length }}>{r.unphased_milestones.map(diamond)}</div>
            )}
          </div>
        </div>
      </div>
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
    const body = { name: form.name.trim(), due_date: form.due_date, phase_id: form.phase_id || null, owner_id: form.owner_id || null, at_risk: form.status === 'at_risk', client_visible: form.client_visible, deliverable: form.deliverable.trim() || null };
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
    update.mutate({ milestone, patch }, handlers);
  };

  return (
    <div className="ms-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <form className="ms-dialog" role="dialog" aria-modal="true" aria-labelledby="ms-new" onSubmit={submit} noValidate>
        <header><h3 id="ms-new">{t(milestone ? 'Edit milestone' : 'New milestone')}</h3><button type="button" aria-label={t('Close')} onClick={onClose}>×</button></header>
        {error && <div className="form-alert" role="alert">{error}</div>}
        <div className="field"><label htmlFor="ms-title">{t('Title')}</label><input id="ms-title" className="input" autoFocus placeholder={t('Enter milestone name')} value={form.name} onChange={(e) => set('name', e.target.value)} /></div>
        <div className="ms-two">
          <div className="field"><label htmlFor="ms-phase">{t('Phase')}</label>
            <select id="ms-phase" className="input" value={form.phase_id} onChange={(e) => set('phase_id', e.target.value)}>
              <option value="">{t('No phase')}</option>
              {r.phases.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select></div>
          <div className="field"><label htmlFor="ms-status">{t('Status')}</label>
            <select id="ms-status" className="input" value={form.status} onChange={(e) => set('status', e.target.value)}>
              <option value="planned">{t('Planned')}</option>
              <option value="at_risk">{t('At risk')}</option>
            </select></div>
          <div className="field"><label htmlFor="ms-due">{t('Due date')}</label><input id="ms-due" type="date" className="input" value={form.due_date} onChange={(e) => set('due_date', e.target.value)} /></div>
          <div className="field"><label htmlFor="ms-owner">{t('Owner')}</label>
            <select id="ms-owner" className="input" value={form.owner_id} onChange={(e) => set('owner_id', e.target.value)}>
              <option value="">{t('Unassigned')}</option>
              {(members.data ?? []).map((m) => <option key={m.user_id} value={m.user_id}>{m.name}</option>)}
            </select></div>
        </div>
        <div className="field"><label htmlFor="ms-deliverable">{t('Deliverable')}</label><textarea id="ms-deliverable" className="input ms-text" rows={3} placeholder={t('What is handed over when the milestone is reached')} value={form.deliverable} onChange={(e) => set('deliverable', e.target.value)} /></div>
        <label className="ms-check"><input type="checkbox" checked={form.client_visible} onChange={(e) => set('client_visible', e.target.checked)} />{t('Visible to the client')}</label>
        {milestone && <label className="ms-check"><input type="checkbox" checked={form.done} onChange={(e) => set('done', e.target.checked)} />{t('Milestone reached')}</label>}
        {confirming && milestone && (
          <div className="form-alert" role="alertdialog" aria-label={t('Delete milestone?')}>
            {t('Delete this milestone? Its tasks lose the link.')}{' '}
            <button type="button" className="btn secondary" disabled={busy} onClick={() => setConfirming(false)}>{t('Keep')}</button>{' '}
            <button type="button" className="btn" disabled={busy} onClick={() => remove.mutate(milestone.id, { onSuccess: onClose, onError: (err) => setError(parseApiError(err).message) })}>{t('Delete')}</button>
          </div>
        )}
        <footer>
          {milestone && !confirming && <button type="button" className="btn secondary" style={{ marginRight: 'auto' }} disabled={busy} onClick={() => setConfirming(true)}>{t('Delete milestone')}</button>}
          <button type="button" className="btn secondary" onClick={onClose}>{t('Cancel')}</button>
          <button type="submit" className="btn" disabled={busy}>{t(milestone ? (update.isPending ? 'Saving…' : 'Save') : create.isPending ? 'Creating…' : 'Create')}</button>
        </footer>
      </form>
    </div>
  );
}
