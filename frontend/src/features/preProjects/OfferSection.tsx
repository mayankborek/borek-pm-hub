import { useRef, useState, type FormEvent, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { paths } from '@/app/routes';
import { ApiError, describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { translate } from '@/shared/prefs/translate';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { LockIcon, OfferMissing } from './OfferNotes';
import {
  downloadOffer,
  useProjectOfferMutations,
  useOfferMutations,
  usePreProjectOffer,
  usePreProjectOptions,
  type Offer,
  type OfferInput,
  type OfferMilestone,
  type OfferPhase,
  type OfferState,
  type OfferStatus,
  type OfferVersion,
  type ProjectOfferInput,
} from './preProjectsApi';
import './preProjects.css';

/** `accepting` is only on screen: the Project Manager pressed the button and the server is creating the project. */
type ShownStatus = OfferStatus | 'accepting';
export const OFFER_STATUS_LABEL: Record<ShownStatus, string> = {
  reading: 'Reading',
  failed: 'Could not read',
  draft: 'Check and send',
  locked: 'Locked',
  sent: 'With Project Manager',
  accepting: 'Accepting',
  accepted: 'Accepted · project created',
  incomplete: 'Incomplete',
};
const FILE_TYPES = '.pdf,.doc,.docx,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const LOCK_WARNING = 'The offer is locked once you save it. Nobody can change or replace it afterwards.';

/** What the server refuses, in the user's language; anything else as the server words it. */
const PROBLEMS: Record<string, string> = {
  DUPLICATE_CODE: 'This project code is already used by a project or another offer.',
  OFFER_LOCKED: 'This offer can’t be changed. Changes to scope or dates go through a change request.',
  NO_PROJECT_MANAGER: 'A Manager has to assign a Project Manager before the offer can be sent.',
  OFFER_OUTDATED: 'The project can’t be created: a team member or the client is no longer active. An Administrator has to activate them again.',
  ALREADY_CREATED: 'The project was already created from this offer.',
  VERSION_CONFLICT: 'This was changed by someone else. Reload and try again.',
};
function offerError(err: unknown, fallback: string): string {
  if (!(err instanceof ApiError)) return translate(fallback);
  const { code, details } = (err.body as { error?: { code?: string; details?: { message?: string }[] } } | undefined)?.error ?? {};
  if (code && PROBLEMS[code]) return translate(PROBLEMS[code]);
  if (err.status === 422 && details?.[0]?.message) return translate(details[0].message);
  return describeApiError(err, translate(fallback));
}

export const OfferStatusBadge = ({ status }: { status: ShownStatus }) => {
  const { t } = usePrefs();
  return <span className={`pp-badge pp-offer-${status}`}>{t(OFFER_STATUS_LABEL[status])}</span>;
};

const day = (iso: string) => new Date(iso).toLocaleDateString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
const size = (bytes: number | null) => (bytes === null ? '' : bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`);

/** The history of an offer: every save is a version, the older ones stay available. */
function VersionList({ offer }: { offer: Offer }) {
  const { t } = usePrefs();
  const toast = useToast();
  return (
    <section className="pp-versions" aria-label={t('Versions')}>
      <h4>{t('Versions')}</h4>
      <ul>
        {offer.versions.map((v: OfferVersion) => (
          <li key={v.id}>
            <b>v{v.number}</b>
            <span>{v.source === 'uploaded' ? (v.file_name ?? t('Uploaded file')) : t('Created with the form')}{v.size_bytes ? ` · ${size(v.size_bytes)}` : ''}</span>
            <span className="pp-muted">{day(v.created_at)} · {v.created_by.name}</span>
            <button type="button" className="pp-link" onClick={() => downloadOffer(offer, v).catch((e) => toast.error(describeApiError(e, t('The file could not be downloaded.'))))}>
              {v.source === 'uploaded' ? t('Download') : t('Export PDF')}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

const blankPhase = (): OfferPhase => ({ name: '', start_date: '', end_date: '' });
const blankMilestone = (): OfferMilestone => ({ title: '', phase: null, due_date: '', deliverable: null });

/** Phases and milestones as editable rows. */
function PlanEditor({ phases, milestones, onChange }: { phases: OfferPhase[]; milestones: OfferMilestone[]; onChange: (p: OfferPhase[], m: OfferMilestone[]) => void }) {
  const { t } = usePrefs();
  const setPhase = (i: number, patch: Partial<OfferPhase>) => {
    const old = phases[i].name;
    const next = phases.map((p, j) => (j === i ? { ...p, ...patch } : p));
    // A renamed phase keeps its milestones.
    onChange(next, patch.name !== undefined ? milestones.map((m) => (m.phase === old ? { ...m, phase: patch.name || null } : m)) : milestones);
  };
  const setMs = (i: number, patch: Partial<OfferMilestone>) => onChange(phases, milestones.map((m, j) => (j === i ? { ...m, ...patch } : m)));
  return (
    <div className="pp-plan">
      <fieldset>
        <legend>{t('Phases')}</legend>
        {phases.map((p, i) => (
          <div className="pp-row" key={i}>
            <input className="input" aria-label={t('Phase name')} placeholder={t('Phase name')} value={p.name} maxLength={200} required onChange={(e) => setPhase(i, { name: e.target.value })} />
            <input className="input" aria-label={t('Start')} type="date" value={p.start_date} required onChange={(e) => setPhase(i, { start_date: e.target.value })} />
            <input className="input" aria-label={t('End')} type="date" value={p.end_date} min={p.start_date} required onChange={(e) => setPhase(i, { end_date: e.target.value })} />
            <button type="button" className="pp-link" onClick={() => onChange(phases.filter((_, j) => j !== i), milestones.map((m) => (m.phase === p.name ? { ...m, phase: null } : m)))}>{t('Remove')}</button>
          </div>
        ))}
        <button type="button" className="pp-link" onClick={() => onChange([...phases, blankPhase()], milestones)}>+ {t('Add phase')}</button>
      </fieldset>
      <fieldset>
        <legend>{t('Milestones')}</legend>
        {milestones.map((m, i) => (
          <div className="pp-row pp-row-ms" key={i}>
            <input className="input" aria-label={t('Milestone title')} placeholder={t('Milestone title')} value={m.title} maxLength={200} required onChange={(e) => setMs(i, { title: e.target.value })} />
            <select className="input" aria-label={t('Phase')} value={m.phase ?? ''} onChange={(e) => setMs(i, { phase: e.target.value || null })}>
              <option value="">{t('No phase')}</option>
              {phases.filter((p) => p.name.trim()).map((p) => <option key={p.name} value={p.name}>{p.name}</option>)}
            </select>
            <input className="input" aria-label={t('Date')} type="date" value={m.due_date} required onChange={(e) => setMs(i, { due_date: e.target.value })} />
            <input className="input" aria-label={t('Deliverable')} placeholder={t('Deliverable')} value={m.deliverable ?? ''} maxLength={2000} onChange={(e) => setMs(i, { deliverable: e.target.value || null })} />
            <button type="button" className="pp-link" onClick={() => onChange(phases, milestones.filter((_, j) => j !== i))}>{t('Remove')}</button>
          </div>
        ))}
        <button type="button" className="pp-link" onClick={() => onChange(phases, [...milestones, blankMilestone()])}>+ {t('Add milestone')}</button>
      </fieldset>
    </div>
  );
}

type OfferDraft<T extends ProjectOfferInput> = { form: T; file: File | null };

/** Save and lock. With `file`, the form holds the phases and milestones found in it, to be completed. */
function OfferFormDialog<T extends ProjectOfferInput>({ draft, head, check, save, onClose }: {
  draft: OfferDraft<T>;
  /** The fields above the phases: they differ between a Pre-Project and a project. */
  head: (form: T, set: (patch: Partial<T>) => void) => ReactNode;
  check?: (form: T) => string;
  save: (draft: OfferDraft<T>) => Promise<unknown>;
  onClose: () => void;
}) {
  const { t } = usePrefs();
  const toast = useToast();
  const { file, form: initial } = draft;
  const [f, setF] = useState<T>(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const title = t(file ? 'Upload offer' : 'Create offer');
  const set = (patch: Partial<T>) => { setF({ ...f, ...patch }); setError(''); };
  const setPlan = (patch: Partial<ProjectOfferInput>) => set(patch as Partial<T>);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const missing = !f.phases.length ? 'Add at least one phase.' : !f.milestones.length ? 'Add at least one milestone.' : (check?.(f) ?? '');
    setError(missing && t(missing));
    if (missing) return;
    setBusy(true);
    try {
      await save({ form: f, file });
      toast.success(t('Offer saved and locked'));
      onClose();
    } catch (err) {
      setError(offerError(err, 'The offer could not be saved.'));
      setBusy(false);
    }
  };
  return (
    <div className="pp-modal-bg" role="presentation">
      <form className="pp-modal" role="dialog" aria-modal="true" aria-label={title} onSubmit={(e) => void submit(e)}>
        <h2>{title}</h2>
        {file && <p className="pp-muted">{file.name} · {size(file.size)}</p>}
        {file && <p className="pp-note" role="note">{initial.phases.length || initial.milestones.length ? t('Found in the file: {p} phases, {m} milestones. Check them and complete what is missing.', { p: initial.phases.length, m: initial.milestones.length }) : t('No phases or milestones were found in the file. Add them below.')}</p>}
        {head(f, set)}
        <PlanEditor phases={f.phases} milestones={f.milestones} onChange={(phases, milestones) => setPlan({ phases, milestones })} />
        <label>{t('Summary')}<textarea className="input" rows={3} value={f.summary ?? ''} onChange={(e) => setPlan({ summary: e.target.value || null })} /></label>
        <label>{t('Scope')}<textarea className="input" rows={4} value={f.scope ?? ''} onChange={(e) => setPlan({ scope: e.target.value || null })} /></label>
        <p className="pp-lock"><LockIcon />{t(LOCK_WARNING)}</p>
        {error && <p className="pp-error" role="alert">{error}</p>}
        <div className="pp-actions">
          <button type="button" className="btn secondary" onClick={onClose}>{t('Cancel')}</button>
          <button type="submit" className="btn" disabled={busy}>{t(busy ? 'Saving…' : 'Save and lock')}</button>
        </div>
      </form>
    </div>
  );
}

/** What a new project needs besides the plan: name, code and team. */
function NewProjectFields({ clientName, form: f, set }: { clientName: string; form: OfferInput; set: (patch: Partial<OfferInput>) => void }) {
  const { t } = usePrefs();
  const candidates = usePreProjectOptions().data?.team ?? [];
  return (
    <>
      <div className="pp-grid">
        <label>{t('Client')}<input className="input" value={clientName} disabled /></label>
        <label>{t('Project name')} *<input className="input" required autoFocus value={f.project_name} maxLength={200} onChange={(e) => set({ project_name: e.target.value })} /></label>
        <label>{t('Project code')} *<input className="input" required value={f.project_code} minLength={2} maxLength={20} pattern="[A-Za-z0-9][A-Za-z0-9_\-]+" title={t('2 to 20 characters: letters, digits, “_” or “-”.')} placeholder="ABC-01" onChange={(e) => set({ project_code: e.target.value })} /></label>
      </div>
      <fieldset className="pp-team">
        <legend>{t('Team members')}</legend>
        {f.team.length > 0 && (
          <ul>
            {f.team.map((id) => {
              const name = candidates.find((p) => p.id === id)?.name ?? t('No longer available');
              return <li key={id}>{name}<button type="button" aria-label={`${t('Remove')} ${name}`} onClick={() => set({ team: f.team.filter((x) => x !== id) })}>×</button></li>;
            })}
          </ul>
        )}
        <select className="input" aria-label={t('Add team member')} value="" onChange={(e) => e.target.value && set({ team: [...f.team, e.target.value] })}>
          <option value="">{t('Add team member')}</option>
          {candidates.filter((p) => !f.team.includes(p.id)).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <small>{t('The Project Manager who accepts the offer leads the project.')}</small>
      </fieldset>
    </>
  );
}

/** "Upload offer" (reads the file first) and "Create offer". */
function AddOfferButtons<T extends ProjectOfferInput>({ start, read, onDraft }: { start: T; read: ReturnType<typeof useProjectOfferMutations>['read']; onDraft: (draft: OfferDraft<T>) => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const pick = (file: File | undefined) => {
    if (input.current) input.current.value = '';
    if (!file) return;
    read.mutate(file, {
      onSuccess: (plan) => onDraft({ form: { ...start, ...plan }, file }),
      onError: (err) => toast.error(offerError(err, 'The file could not be read.')),
    });
  };
  return (
    <div className="pp-actions pp-left">
      <input ref={input} type="file" hidden accept={FILE_TYPES} onChange={(e) => pick(e.target.files?.[0])} />
      <button type="button" className="btn" disabled={read.isPending} onClick={() => input.current?.click()}>{t(read.isPending ? 'Reading the file…' : 'Upload offer')}</button>
      <button type="button" className="btn secondary" onClick={() => onDraft({ form: start, file: null })}>{t('Create offer')}</button>
    </div>
  );
}

/** What the project is created from, as saved. */
function OfferContent({ offer }: { offer: Offer }) {
  const { t } = usePrefs();
  const { form } = offer;
  if (!form) return null;
  return (
    <>
      <dl className="pp-dl">
        {form.project_name && <div><dt>{t('Project name')}</dt><dd>{form.project_name}</dd></div>}
        {form.project_code && <div><dt>{t('Project code')}</dt><dd>{form.project_code}</dd></div>}
        {offer.team.length > 0 && <div><dt>{t('Team members')}</dt><dd>{offer.team.map((p) => p.name).join(', ')}</dd></div>}
        <div><dt>{t('Summary')}</dt><dd>{form.summary ?? '-'}</dd></div>
        <div><dt>{t('Scope')}</dt><dd>{form.scope ?? '-'}</dd></div>
      </dl>
      <div className="pp-planview">
        <section>
          <h4>{t('Phases')} ({form.phases.length})</h4>
          <ul>{form.phases.map((p) => <li key={p.name}><b>{p.name}</b><span>{day(p.start_date)} – {day(p.end_date)}</span></li>)}</ul>
        </section>
        <section>
          <h4>{t('Milestones')} ({form.milestones.length})</h4>
          <ul>{form.milestones.map((m, i) => <li key={i}><b>{m.title}</b><span>{day(m.due_date)}</span>{(m.phase || m.deliverable) && <small>{[m.phase, m.deliverable].filter(Boolean).join(' · ')}</small>}</li>)}</ul>
        </section>
      </div>
    </>
  );
}

/** Who added the newest version and when, with the warning that it can't be changed. */
function LockedNote({ offer }: { offer: Offer }) {
  const { t } = usePrefs();
  const newest = offer.versions[0];
  if (!newest) return null;
  return (
    <div className="pp-lock" role="note">
      <LockIcon />
      <div>
        <strong>{newest.file_name ?? t('Created with the form')}</strong>
        <span>{t('Added by {who} on {when}', { who: newest.created_by.name, when: day(newest.created_at) })}</span>
        <p>{t('This offer can’t be changed. Changes to scope or dates go through a change request.')}</p>
      </div>
    </div>
  );
}

/** Actions of a Pre-Project's offer: add and send (Account Manager, Manager), accept (Project Manager). */
function OfferActions({ recordId, clientName, pmName, state }: { recordId: string; clientName: string; pmName: string | null; state: OfferState }) {
  const { t } = usePrefs();
  const toast = useToast();
  const navigate = useNavigate();
  const { read, save, send, accept } = useOfferMutations(recordId);
  const [draft, setDraft] = useState<OfferDraft<OfferInput> | null>(null);
  const { offer } = state;
  const last = offer?.form;
  const start: OfferInput = {
    project_name: last?.project_name ?? clientName,
    project_code: last?.project_code ?? '',
    team: last?.team ?? [],
    summary: last?.summary ?? null,
    scope: last?.scope ?? null,
    phases: last?.phases ?? [],
    milestones: last?.milestones ?? [],
  };
  return (
    <>
      {state.can_add && <AddOfferButtons start={start} read={read} onDraft={setDraft} />}
      {offer?.can_send && (
        <div className="pp-actions pp-left">
          <button type="button" className="btn" disabled={!pmName || send.isPending} onClick={() => send.mutate({ version: offer.version }, { onSuccess: () => toast.success(t('Offer sent to the Project Manager')), onError: (err) => toast.error(offerError(err, 'The offer could not be sent.')) })}>{t('Send to Project Manager')}</button>
          <span className="pp-muted">{pmName ? t('Not sent yet. {who} sees the offer once you send it.', { who: pmName }) : t(PROBLEMS.NO_PROJECT_MANAGER)}</span>
        </div>
      )}
      {offer?.can_accept && (
        <div className="pp-decide">
          <p>{t('When you accept, the project is created with the dates, phases, milestones and team of this offer.')}</p>
          <div className="pp-actions pp-left">
            <button type="button" className="btn" disabled={accept.isPending} onClick={() => accept.mutate(offer.version, { onSuccess: (r) => { toast.success(t('Project created')); navigate(paths.project(r.project_id)); }, onError: (err) => toast.error(offerError(err, 'The project could not be created.')) })}>{t(accept.isPending ? 'Creating the project…' : 'Accept offer')}</button>
          </div>
        </div>
      )}
      {draft && (
        <OfferFormDialog
          draft={draft}
          head={(form, set) => <NewProjectFields clientName={clientName} form={form} set={set} />}
          check={(form) => (form.team.length ? '' : 'Add at least one team member.')}
          save={(d) => save.mutateAsync({ ...d, version: offer?.version })}
          onClose={() => setDraft(null)}
        />
      )}
    </>
  );
}

interface OfferPanelProps {
  state: OfferState | undefined;
  loading: boolean;
  error: boolean;
  refetch: () => void;
  /** Off where the page shows the status already. */
  badge?: boolean;
  children: (state: OfferState) => ReactNode;
}

/** The Project Offer section: missing, being prepared, incomplete or locked; the actions come from the caller. */
function OfferPanel({ state, loading, error, refetch, badge = true, children }: OfferPanelProps) {
  const { t } = usePrefs();
  if (error) return <ErrorState title="We couldn’t load the offer" onRetry={refetch} />;
  if (loading || !state) return <LoadingState title="Loading offer" />;
  const { offer } = state;
  return (
    <section className="pp-card" aria-label={t('Project Offer')}>
      <header className="pp-card-head">
        <h3>{t('Project Offer')}</h3>
        {badge && offer && <OfferStatusBadge status={offer.status} />}
      </header>
      {state.missing && <OfferMissing />}
      {!offer && !state.missing && <p className="pp-muted">{t(state.not_sent ? 'The offer is being prepared. You see it once it is sent to you.' : 'There is no offer yet.')}</p>}
      {offer?.status === 'incomplete' && <p className="pp-note" role="note">{t('This offer was saved before offers held the project name, code and team. Complete it once; then it is locked.')}</p>}
      {offer && offer.status !== 'incomplete' && <LockedNote offer={offer} />}
      {children(state)}
      {offer && <OfferContent offer={offer} />}
      {offer && offer.versions.length > 0 && <VersionList offer={offer} />}
    </section>
  );
}

/** The offer on a Pre-Project. */
export function PreProjectOffer({ recordId, clientName, pmName }: { recordId: string; clientName: string; pmName: string | null }) {
  const query = usePreProjectOffer(recordId);
  return (
    <OfferPanel state={query.data} loading={query.isLoading} error={query.isError} refetch={() => void query.refetch()} badge={false}>
      {(state) => <OfferActions recordId={recordId} clientName={clientName} pmName={pmName} state={state} />}
    </OfferPanel>
  );
}

/** The offer of a project that exists already: added once, with the phases and milestones it holds. */
export function DeliveryProjectOffer({ projectId, state, loading, refetch }: { projectId: string; state: OfferState | undefined; loading: boolean; refetch: () => void }) {
  const { t } = usePrefs();
  const { read, save } = useProjectOfferMutations(projectId);
  const [draft, setDraft] = useState<OfferDraft<ProjectOfferInput> | null>(null);
  return (
    <OfferPanel state={state} loading={loading} error={false} refetch={refetch}>
      {(s) => (
        <>
          {s.can_add && <AddOfferButtons start={{ summary: null, scope: null, phases: [], milestones: [] }} read={read} onDraft={setDraft} />}
          {draft && (
            <OfferFormDialog
              draft={draft}
              head={() => <p className="pp-muted">{t('The offer takes name, code, client and team from the project. The project’s own phases and milestones stay as they are.')}</p>}
              save={(d) => save.mutateAsync(d)}
              onClose={() => setDraft(null)}
            />
          )}
        </>
      )}
    </OfferPanel>
  );
}
