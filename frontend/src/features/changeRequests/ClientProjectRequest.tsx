import { useRef, useState, type FormEvent } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill } from '@/shared/ui/Pill';
import { useToast } from '@/shared/ui/Toast';
import { useAuth } from '@/features/auth/AuthContext';
import { ConfirmDialog } from '@/features/admin/Dialog';
import '@/features/admin/adminLegacy.css';
import '@/features/client/clientPortal.css';
import {
  useProjectMilestones,
  useSaveAssessment,
  useSendToClient,
  useStartReview,
  type AssessmentDraft,
  type CrSize,
  type ImpactUnit,
  type StaffCr,
} from './changeRequestsStaffApi';
import { crFieldErrors, describeCrError, requiredText } from './describeCrError';
import { amount, scheduleText } from './impact';
import { Conversation, DecisionRecord, DELIVERY, Description, STATUS, daysBetween, fmtDate, num } from './ProjectChangeRequestsPage';
import { WorkflowSteps } from './WorkflowSteps';

const UNITS: [ImpactUnit, string][] = [['hours', 'Hours'], ['days', 'Days'], ['weeks', 'Weeks']];
export const SIZE_LABEL: Record<CrSize, string> = { major: 'Major', medium: 'Medium', minor: 'Minor' };

/**
 * One request of a client project, for staff. The client's Account Manager (`canAssess`) reviews, assesses and sends it;
 * Project Managers and Managers read and comment. The client decides, in their portal. The server enforces all of it.
 */
export function ClientProjectRequest({ cr, projectId, canAssess }: { cr: StaffCr; projectId: string; canAssess: boolean }) {
  const { t } = usePrefs();
  const isPm = useAuth().user?.role === 'pm';
  const byClient = !!cr.sent_to_client_at;
  const hint = {
    pending: canAssess ? 'Start the review, then add the impact and send it to the client.' : 'The Account Manager assesses this request and the client decides. You can read and comment.',
    in_review: canAssess ? 'Add the impact, then send it to the client for approval.' : 'The Account Manager assesses this request and the client decides. You can read and comment.',
    waiting_for_client: 'Sent to the client. The assessment is read-only while they decide.',
    approved: byClient ? 'The client approved this change.' : 'This request was decided before client approval was introduced.',
    declined: byClient ? 'The client declined this change. The delivery dates stay unchanged.' : 'This request was decided before client approval was introduced.',
  }[cr.status];

  return (
    <>
      <p className="crw-hint">{t(hint)}</p>
      <WorkflowSteps cr={cr} />
      <div className="crq-grid">
        <div className="crq-col">
          {canAssess && cr.status === 'pending' && <StartReview cr={cr} projectId={projectId} />}
          {canAssess && cr.status === 'in_review' && <AssessmentForm key={cr.id} cr={cr} projectId={projectId} />}
          {cr.status === 'approved' && <Planning projectId={projectId} isPm={isPm} />}
          <Description cr={cr} projectId={projectId} />
          <div className="req-card crq-panel"><Conversation cr={cr} projectId={projectId} /></div>
          {cr.decided_at && !byClient && <DecisionRecord cr={cr} />}
        </div>
        <div className="crq-col">
          <Details cr={cr} />
        </div>
      </div>
    </>
  );
}

function StartReview({ cr, projectId }: { cr: StaffCr; projectId: string }) {
  const { t } = usePrefs();
  const toast = useToast();
  const start = useStartReview(projectId, cr);
  const started = useRef(false); // a double click arrives before `isPending` is rendered
  const begin = async () => {
    if (started.current) return;
    started.current = true;
    try {
      await start.mutateAsync();
      toast.success(t('{code} is now in review. The client can see this.', { code: cr.code }));
    } catch (err) {
      toast.error(describeCrError(err, t('The review could not be started.')));
    } finally {
      started.current = false;
    }
  };
  return (
    <div className="req-card crq-panel">
      <h3>{t('Review this request')}</h3>
      <p className="crw-hint">{t('The client sees that the review has started. Your assessment stays internal until you send it.')}</p>
      <div className="crw-actions">
        <button type="button" className="btn primary" disabled={start.isPending} onClick={() => void begin()}>
          {start.isPending ? t('Starting…') : t('Start review')}
        </button>
      </div>
    </div>
  );
}

interface Form {
  milestone_id: string;
  date: string;
  schedule: string;
  scheduleUnit: ImpactUnit;
  effort: string;
  effortUnit: ImpactUnit;
  scope: string;
  size: CrSize | '';
}

const formOf = (cr: StaffCr): Form => ({
  milestone_id: cr.milestone?.id ?? '',
  date: cr.requested_date ?? '',
  schedule: cr.impact_schedule_value?.toString() ?? '',
  scheduleUnit: cr.impact_schedule_unit ?? 'days',
  effort: cr.impact_effort_value?.toString() ?? '',
  effortUnit: cr.impact_effort_unit ?? 'hours',
  scope: cr.impact_scope ?? '',
  size: cr.size ?? '',
});

/** Impact on schedule, effort and scope. Saved as a draft the client never sees, then sent to them once. */
function AssessmentForm({ cr, projectId }: { cr: StaffCr; projectId: string }) {
  const { t } = usePrefs();
  const toast = useToast();
  const milestones = useProjectMilestones(projectId);
  const save = useSaveAssessment(projectId, cr.id);
  const send = useSendToClient(projectId, cr.id);
  // The request as this form was filled from it. A newer version from someone else is announced, not overwritten.
  const [base, setBase] = useState(cr);
  const [f, setF] = useState(() => formOf(cr));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState('');
  const [confirming, setConfirming] = useState(false);
  const working = useRef(false); // a double click arrives before `busy` is rendered
  const busy = save.isPending || send.isPending;
  const outdated = cr.version > base.version;

  const options = (milestones.data ?? []).filter((m) => (!m.done && m.client_visible) || m.id === f.milestone_id);
  const milestone = options.find((m) => m.id === f.milestone_id) ?? (base.milestone?.id === f.milestone_id ? base.milestone : undefined);
  const set = <K extends keyof Form>(k: K, v: Form[K], ...fields: string[]) => {
    setF((x) => ({ ...x, [k]: v, ...(k === 'milestone_id' && { date: '' }) }));
    setErrors((x) => Object.fromEntries(Object.entries(x).filter(([name]) => !fields.includes(name))));
  };

  // With a milestone the schedule impact is the distance between its date and the new one, so the two always agree.
  const newDate = milestone && f.date && f.date !== milestone.due_date ? f.date : null;
  const schedule = milestone ? (newDate ? daysBetween(milestone.due_date, newDate) : 0) : num(f.schedule);
  const effort = num(f.effort);
  const draft: AssessmentDraft = {
    milestone_id: f.milestone_id || null,
    requested_date: newDate,
    impact_schedule_value: schedule,
    impact_schedule_unit: schedule === null ? null : milestone ? 'days' : f.scheduleUnit,
    impact_effort_value: effort,
    impact_effort_unit: effort === null ? null : f.effortUnit,
    impact_scope: f.scope.trim() || null,
    size: f.size || null,
  };
  const saved: AssessmentDraft = { ...base, milestone_id: base.milestone?.id ?? null, size: base.size ?? null };
  const dirty = (Object.keys(draft) as (keyof AssessmentDraft)[]).some((k) => draft[k] !== saved[k]);

  const check = (complete: boolean) => {
    const found: Record<string, string> = {};
    for (const [field, value] of [['impact_schedule_value', schedule], ['impact_effort_value', effort]] as const) {
      if (value !== null && !Number.isInteger(value)) found[field] = 'Enter a whole number.';
      else if (complete && value === null) found[field] = requiredText(field);
    }
    if (effort !== null && effort < 0) found.impact_effort_value = 'Effort can not be negative.';
    if (complete && !draft.impact_scope) found.impact_scope = requiredText('impact_scope');
    setErrors(found);
    setProblem(Object.keys(found).length && complete ? t('The assessment is not complete. Please check the marked fields.') : '');
    return !Object.keys(found).length;
  };
  const failed = (err: unknown, fallback: string) => {
    setErrors(crFieldErrors(err));
    setProblem(describeCrError(err, t(fallback)));
  };
  const store = async () => {
    const now = await save.mutateAsync({ ...draft, version: base.version });
    setBase(now);
    return now;
  };

  const onSave = async (e: FormEvent) => {
    e.preventDefault();
    if (working.current || !check(false)) return;
    working.current = true;
    try {
      await store();
      toast.success(t('Assessment saved. The client does not see it yet.'));
    } catch (err) {
      failed(err, 'The assessment could not be saved.');
    } finally {
      working.current = false;
    }
  };
  const onSend = async () => {
    if (working.current) return;
    working.current = true;
    try {
      const now = dirty ? await store() : base;
      await send.mutateAsync(now.version);
      toast.success(t('{code} was sent to the client for approval.', { code: cr.code }));
    } catch (err) {
      failed(err, 'The assessment could not be sent.');
      setConfirming(false);
    } finally {
      working.current = false;
    }
  };

  const invalid = (field: string) => (errors[field] ? { 'aria-invalid': true as const } : {});
  const error = (field: string) => errors[field] && <em role="alert">{t(errors[field])}</em>;

  return (
    <div className="req-card crq-panel">
      <h3>{t('Impact assessment')}</h3>
      <p className="crw-hint">{t('Only you and the project team see this until you send it. Effort always stays internal.')}</p>
      {outdated && !busy && (
        <p className="crw-error" role="alert">
          {t('This request was changed in the meantime.')}
          <button type="button" onClick={() => { setBase(cr); setF(formOf(cr)); setErrors({}); setProblem(''); }}>{t('Load the latest version')}</button>
        </p>
      )}
      <form className="crw-form" onSubmit={(e) => void onSave(e)} noValidate>
        <div className="crw-two">
          <label>
            {t('Affected milestone')}
            <select value={f.milestone_id} onChange={(e) => set('milestone_id', e.target.value, 'milestone_id', 'requested_date', 'impact_schedule_value')} {...invalid('milestone_id')}>
              <option value="">{t('No milestone')}</option>
              {milestone && !options.some((m) => m.id === milestone.id) && <option value={milestone.id}>{milestone.code} · {milestone.name}</option>}
              {options.map((m) => <option key={m.id} value={m.id}>{m.code} · {m.name}</option>)}
            </select>
            {milestone && <small>{t('Current date')}: {fmtDate(milestone.due_date)}</small>}
            {error('milestone_id')}
          </label>
          {milestone && (
            <label>
              {t('Proposed new date')}
              <input type="date" value={f.date} onChange={(e) => set('date', e.target.value, 'requested_date', 'impact_schedule_value', 'milestone_id')} {...invalid('requested_date')} />
              <small>{t('Leave empty to keep the current date.')}</small>
              {error('requested_date')}
            </label>
          )}
        </div>
        <div className="crw-two">
          <label>
            {t('Schedule impact')}
            {milestone ? (
              <input readOnly value={scheduleText(t, schedule ?? 0, 'days')} />
            ) : (
              <span className="crw-amount">
                <input type="number" step={1} value={f.schedule} onChange={(e) => set('schedule', e.target.value, 'impact_schedule_value')} {...invalid('impact_schedule_value')} />
                <UnitSelect label="Unit of the schedule impact" value={f.scheduleUnit} onChange={(u) => set('scheduleUnit', u)} />
              </span>
            )}
            <small>{t(milestone ? 'Calculated from the two dates.' : '0 = no impact, minus = earlier')}</small>
            {error('impact_schedule_value')}
          </label>
          <label>
            {t('Effort (internal)')}
            <span className="crw-amount">
              <input type="number" step={1} min={0} value={f.effort} onChange={(e) => set('effort', e.target.value, 'impact_effort_value')} {...invalid('impact_effort_value')} />
              <UnitSelect label="Unit of the effort" value={f.effortUnit} onChange={(u) => set('effortUnit', u)} />
            </span>
            <small>{t('The client never sees the effort.')}</small>
            {error('impact_effort_value')}
          </label>
        </div>
        <label>
          {t('Scope impact: what the change means for the client')}
          <textarea rows={3} value={f.scope} onChange={(e) => set('scope', e.target.value, 'impact_scope')} {...invalid('impact_scope')} />
          {error('impact_scope')}
        </label>
        <div className="crw-two">
          <label>
            {t('Size')}
            <select value={f.size} onChange={(e) => set('size', e.target.value as CrSize | '')}>
              <option value="">{t('Not sized yet')}</option>
              {(Object.keys(SIZE_LABEL) as CrSize[]).map((z) => <option key={z} value={z}>{t(SIZE_LABEL[z])}</option>)}
            </select>
          </label>
        </div>
        {problem && <p className="crw-error" role="alert">{problem}</p>}
        <div className="crw-actions">
          <button type="submit" className="btn secondary" disabled={busy || !dirty}>{save.isPending ? t('Saving…') : t('Save assessment')}</button>
          <button type="button" className="btn primary" disabled={busy || outdated} onClick={() => check(true) && setConfirming(true)}>{send.isPending ? t('Sending…') : t('Send to client')}</button>
        </div>
      </form>
      {confirming &&
        createPortal(
          // `.cp` holds the colours and button reset the dialog needs; the staff shells do not have it.
          <div className="cp">
            <ConfirmDialog
              title="Send to client?"
              text="The client is asked to approve or decline this assessment. Once it is sent, it is read-only and can no longer be changed."
              confirm="Send to client"
              busy={busy}
              onConfirm={() => void onSend()}
              onCancel={() => !busy && setConfirming(false)}
            />
          </div>,
          document.body,
        )}
    </div>
  );
}

function UnitSelect({ label, value, onChange }: { label: string; value: ImpactUnit; onChange: (u: ImpactUnit) => void }) {
  const { t } = usePrefs();
  return (
    <select aria-label={t(label)} value={value} onChange={(e) => onChange(e.target.value as ImpactUnit)}>
      {UNITS.map(([u, name]) => <option key={u} value={u}>{t(name)}</option>)}
    </select>
  );
}

/** After the client's approval the work is planned with the screens that already exist. */
function Planning({ projectId, isPm }: { projectId: string; isPm: boolean }) {
  const { t } = usePrefs();
  return (
    <div className="req-card crq-panel">
      <h3>{t('Ready for planning')}</h3>
      <p className="crw-hint">{t(isPm ? 'You can now plan the work for this change.' : 'The Project Manager can now plan the work for this change.')}</p>
      {isPm && (
        <div className="crw-actions">
          <Link className="btn secondary" to={paths.projectMilestones(projectId)}>{t('Milestones')}</Link>
          <Link className="btn secondary" to={paths.projectList(projectId)}>{t('Backlog')}</Link>
        </div>
      )}
    </div>
  );
}

/** The saved assessment and the decision, read-only for everyone. */
function Details({ cr }: { cr: StaffCr }) {
  const { t } = usePrefs();
  const s = STATUS[cr.status];
  const from = cr.assessed_due_date ?? (cr.status === 'approved' ? null : cr.milestone?.due_date);
  // Before the assessment the date is the client's own wish, shown as such below.
  const assessed = cr.impact_schedule_value !== null;
  const asked = cr.client_requested_date ?? (cr.status === 'pending' ? cr.requested_date : null);
  return (
    <div className="req-card crq-panel crq-side">
      <h3>{t('Request details')}</h3>
      <div className="crq-line"><span>{t('Status')}</span><Pill tone={s.tone}>{s.label}</Pill></div>
      {cr.sent_to_client_at && <div className="crq-line"><span>{t('Sent to the client')}</span><b>{fmtDate(cr.sent_to_client_at)}</b></div>}
      {cr.decided_by && cr.decided_at && <div className="crq-line"><span>{t('Decided')}</span><b>{cr.decided_by.name} · {fmtDate(cr.decided_at)}</b></div>}
      {cr.decision_note && cr.sent_to_client_at && <dl className="crq-dl"><dt>{t('Decision note')}</dt><dd>{cr.decision_note}</dd></dl>}
      <hr />
      <p className="crq-eyebrow">{t('Schedule impact')}</p>
      <strong className="crq-big">{assessed ? scheduleText(t, cr.impact_schedule_value!, cr.impact_schedule_unit) : t('Not assessed')}</strong>
      {cr.status !== 'approved' && <p className="req-hint">{t(cr.status === 'declined' ? 'The original milestone date remains in effect.' : 'Delivery dates stay unchanged until approval.')}</p>}
      {(cr.milestone || cr.client_milestone) && (
        <div className="crq-datelist">
          <div><small>{t('Milestone')}</small><b>{(cr.milestone ?? cr.client_milestone)!.code} · {(cr.milestone ?? cr.client_milestone)!.name}</b></div>
          {asked && <div><small>{t('Originally requested date')}</small><b>{fmtDate(asked)}</b></div>}
          {from && <div><small>{t(cr.status === 'approved' ? 'Previous date' : 'Current date')}</small><b>{fmtDate(from)}</b></div>}
          {assessed && cr.requested_date && <div><small>{t(cr.status === 'approved' ? 'New date' : 'Proposed new date')}</small><b>{fmtDate(cr.requested_date)}</b></div>}
        </div>
      )}
      <dl className="crq-dl">
        {cr.impact_effort_value !== null && <><dt>{t('Effort (internal)')}</dt><dd>{amount(t, cr.impact_effort_value, cr.impact_effort_unit)}</dd></>}
        {cr.impact_scope && <><dt>{t('Scope impact')}</dt><dd>{cr.impact_scope}</dd></>}
        {cr.size && <><dt>{t('Size')}</dt><dd>{t(SIZE_LABEL[cr.size])}</dd></>}
      </dl>
      {cr.delivery && <div className="crq-line"><span>{t('Delivery')}</span><b>{t(DELIVERY[cr.delivery])}</b></div>}
    </div>
  );
}
