import { useRef, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import {
  downloadOffer,
  emptyForm,
  useCreateProjectFromOffer,
  useOfferMutations,
  useProjectPreview,
  usePreProjectOffer,
  type Offer,
  type OfferForm,
  type OfferMilestone,
  type OfferPhase,
  type OfferState,
  type OfferStatus,
  type OfferVersion,
  type ProjectFromOffer,
} from './preProjectsApi';
import './preProjects.css';

const STATUS_LABEL: Record<OfferStatus, string> = { draft: 'Draft', sent: 'Sent', accepted: 'Accepted', declined: 'Declined' };
const NEXT: Record<OfferStatus, { to: OfferStatus; label: string }[]> = {
  draft: [{ to: 'sent', label: 'Mark as sent' }],
  sent: [{ to: 'accepted', label: 'Mark as accepted' }, { to: 'declined', label: 'Mark as declined' }],
  accepted: [],
  declined: [],
};

export const OfferStatusBadge = ({ status }: { status: OfferStatus }) => {
  const { t } = usePrefs();
  return <span className={`pp-badge pp-offer-${status}`}>{t(STATUS_LABEL[status])}</span>;
};

const day = (iso: string) => new Date(iso).toLocaleDateString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
const size = (bytes: number | null) => (bytes === null ? '' : bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`);

/** The history of an offer: every save is a version, the older ones stay available. */
export function VersionList({ offer }: { offer: Offer }) {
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

/** Phases and milestones as editable rows (used by Create offer and by the review before the project is made). */
export function PlanEditor({ phases, milestones, onChange }: { phases: OfferPhase[]; milestones: OfferMilestone[]; onChange: (p: OfferPhase[], m: OfferMilestone[]) => void }) {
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

/** Create offer: client, summary, scope, phases (name, start, end) and milestones (title, phase, date, deliverable). */
function OfferFormDialog({ recordId, initial, version, onClose }: { recordId: string; initial: OfferForm; version: number | null; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const { save } = useOfferMutations(recordId);
  const [f, setF] = useState<OfferForm>(initial);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate({ form: f, version }, { onSuccess: () => { toast.success(t('Offer saved as a new version')); onClose(); }, onError: (err) => toast.error(describeApiError(err, t('The offer could not be saved.'))) });
  };
  return (
    <div className="pp-modal-bg" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <form className="pp-modal" role="dialog" aria-label={t('Create offer')} onSubmit={submit}>
        <h2>{t('Create offer')}</h2>
        <label>{t('Client')}<input className="input" required value={f.client} maxLength={200} onChange={(e) => setF({ ...f, client: e.target.value })} /></label>
        <label>{t('Summary')}<textarea className="input" rows={3} value={f.summary ?? ''} onChange={(e) => setF({ ...f, summary: e.target.value || null })} /></label>
        <label>{t('Scope')}<textarea className="input" rows={4} value={f.scope ?? ''} onChange={(e) => setF({ ...f, scope: e.target.value || null })} /></label>
        <PlanEditor phases={f.phases} milestones={f.milestones} onChange={(phases, milestones) => setF({ ...f, phases, milestones })} />
        <div className="pp-actions">
          <button type="button" className="btn secondary" onClick={onClose}>{t('Cancel')}</button>
          <button type="submit" className="btn" disabled={save.isPending}>{save.isPending ? t('Saving…') : t('Save draft')}</button>
        </div>
      </form>
    </div>
  );
}

/** "Create project from offer": the PM reviews the phases and milestones in an editable preview, then confirms. */
function CreateProjectDialog({ recordId, onClose }: { recordId: string; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const navigate = useNavigate();
  const role = useAuth().user?.role;
  const preview = useProjectPreview(recordId, true);
  const create = useCreateProjectFromOffer(recordId);
  const [edit, setEdit] = useState<ProjectFromOffer | null>(null);
  const f = edit ?? preview.data ?? null;
  if (preview.isError) return <div className="pp-modal-bg"><div className="pp-modal"><ErrorState title="We couldn’t prepare the project" onRetry={() => void preview.refetch()} /><div className="pp-actions"><button type="button" className="btn secondary" onClick={onClose}>{t('Close')}</button></div></div></div>;
  if (!f) return <div className="pp-modal-bg"><div className="pp-modal"><LoadingState title="Loading" /></div></div>;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate(f, {
      onSuccess: (r) => { toast.success(t('Project created')); navigate(role === 'manager' ? paths.managerProject(r.project_id) : paths.project(r.project_id)); },
      onError: (err) => toast.error(describeApiError(err, t('The project could not be created.'))),
    });
  };
  const set = (patch: Partial<ProjectFromOffer>) => setEdit({ ...f, ...patch });
  return (
    <div className="pp-modal-bg" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <form className="pp-modal" role="dialog" aria-label={t('Create project from offer')} onSubmit={submit}>
        <h2>{t('Create project from offer')}</h2>
        <p className="pp-muted">{t('Review everything, change what is needed, then confirm. The project, its phases and milestones are created together.')}</p>
        {f.phases.length === 0 && f.milestones.length === 0 && <p className="pp-note" role="note">{t('No phases or milestones were found in the offer. Add them by hand below.')}</p>}
        <div className="pp-grid">
          <label>{t('Project code')}<input className="input" required value={f.code} maxLength={40} placeholder="ABC-01" onChange={(e) => set({ code: e.target.value })} /></label>
          <label>{t('Project name')}<input className="input" required value={f.name} maxLength={200} onChange={(e) => set({ name: e.target.value })} /></label>
          <label>{t('Start')}<input className="input" type="date" value={f.start_date ?? ''} onChange={(e) => set({ start_date: e.target.value || null })} /></label>
          <label>{t('Target end')}<input className="input" type="date" value={f.target_end_date ?? ''} min={f.start_date ?? undefined} onChange={(e) => set({ target_end_date: e.target.value || null })} /></label>
        </div>
        <PlanEditor phases={f.phases} milestones={f.milestones} onChange={(phases, milestones) => set({ phases, milestones })} />
        <div className="pp-actions">
          <button type="button" className="btn secondary" onClick={onClose}>{t('Cancel')}</button>
          <button type="submit" className="btn" disabled={create.isPending}>{create.isPending ? t('Creating…') : t('Confirm and create project')}</button>
        </div>
      </form>
    </div>
  );
}

export interface OfferPanelProps {
  state: OfferState | undefined;
  loading: boolean;
  error: boolean;
  refetch: () => void;
  clientName: string;
  /** Pre-Project: the record id (create / status / create project are available). Delivery project: undefined (upload only). */
  recordId?: string;
  upload: (file: File, version: number | null) => Promise<unknown>;
  uploading: boolean;
}

/** The Project Offer section: Upload offer, Create offer, status, versions, "Create project from offer". */
export function OfferPanel({ state, loading, error, refetch, clientName, recordId, upload, uploading }: OfferPanelProps) {
  const { t } = usePrefs();
  const toast = useToast();
  const file = useRef<HTMLInputElement>(null);
  const [creating, setCreating] = useState(false);
  const [building, setBuilding] = useState(false);
  const mutations = useOfferMutations(recordId ?? '');
  if (error) return <ErrorState title="We couldn’t load the offer" onRetry={refetch} />;
  if (loading || !state) return <LoadingState title="Loading offer" />;
  const offer = state.offer;
  const canEdit = state.can_edit && (offer ? offer.can_edit : true);
  // Viewers read the plan found in an uploaded file; editors review it when they create the project.
  const plan = offer?.form ?? (state.can_edit ? null : offer?.extraction);

  const pick = (files: FileList | null) => {
    const chosen = files?.[0];
    if (file.current) file.current.value = '';
    if (!chosen) return;
    upload(chosen, offer?.version ?? null).then(
      () => toast.success(t('Offer uploaded as a new version')),
      (err) => toast.error(describeApiError(err, t('The offer could not be uploaded.'))),
    );
  };
  const setStatus = (status: OfferStatus) => {
    if (!offer) return;
    mutations.status.mutate({ version: offer.version, status }, { onError: (err) => toast.error(describeApiError(err, t('The status could not be changed.'))) });
  };

  return (
    <section className="pp-card" aria-label={t('Project Offer')}>
      <header className="pp-card-head">
        <h3>{t('Project Offer')}</h3>
        {offer && <OfferStatusBadge status={offer.status} />}
      </header>
      {!offer && !recordId && <p className="pp-missing" role="note"><span aria-hidden="true">⚠</span> <b>{t('Project Offer missing')}</b></p>}
      {!offer && <p className="pp-muted">{t('There is no offer yet.')}</p>}
      {offer && offer.status === 'accepted' && <p className="pp-muted">{t('The offer is accepted. It cannot change: it is the basis of the project.')}</p>}
      {canEdit && (
        <div className="pp-actions pp-left">
          <input ref={file} type="file" hidden accept=".pdf,.doc,.docx,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={(e) => pick(e.target.files)} />
          <button type="button" className="btn secondary" disabled={uploading} onClick={() => file.current?.click()}>{uploading ? t('Uploading…') : t(offer ? 'Upload a new version' : 'Upload offer')}</button>
          {recordId && <button type="button" className="btn secondary" onClick={() => setBuilding(true)}>{t(offer?.form ? 'Edit offer' : 'Create offer')}</button>}
          {recordId && offer && NEXT[offer.status].map((n) => (
            <button key={n.to} type="button" className="btn" disabled={mutations.status.isPending} onClick={() => setStatus(n.to)}>{t(n.label)}</button>
          ))}
        </div>
      )}
      {recordId && offer?.can_create_project && (
        <div className="pp-actions pp-left">
          <button type="button" className="btn" onClick={() => setCreating(true)}>{t('Create project from offer')}</button>
        </div>
      )}
      {plan && (
        <dl className="pp-dl">
          {offer?.form && <div><dt>{t('Summary')}</dt><dd>{offer.form.summary ?? '-'}</dd></div>}
          {offer?.form && <div><dt>{t('Scope')}</dt><dd>{offer.form.scope ?? '-'}</dd></div>}
          <div><dt>{t('Phases')}</dt><dd>{plan.phases.length ? plan.phases.map((p) => `${p.name} (${day(p.start_date)} – ${day(p.end_date)})`).join(' · ') : '-'}</dd></div>
          <div><dt>{t('Milestones')}</dt><dd>{plan.milestones.length ? plan.milestones.map((m) => `${m.title} (${day(m.due_date)})`).join(' · ') : '-'}</dd></div>
        </dl>
      )}
      {plan && !offer?.form && <p className="pp-muted">{t('Phases and milestones were read automatically from the uploaded file.')}</p>}
      {offer && !plan && offer.extraction && (
        <p className="pp-muted">{t('Found in the file: {p} phases, {m} milestones. You review them before the project is created.', { p: offer.extraction.phases.length, m: offer.extraction.milestones.length })}</p>
      )}
      {offer && offer.versions.length > 0 && <VersionList offer={offer} />}
      {building && recordId && <OfferFormDialog recordId={recordId} initial={offer?.form ?? emptyForm(clientName)} version={offer?.version ?? null} onClose={() => setBuilding(false)} />}
      {creating && recordId && <CreateProjectDialog recordId={recordId} onClose={() => setCreating(false)} />}
    </section>
  );
}

/** The offer on a Pre-Project. */
export function PreProjectOffer({ recordId, clientName }: { recordId: string; clientName: string }) {
  const query = usePreProjectOffer(recordId);
  const { upload } = useOfferMutations(recordId);
  return (
    <OfferPanel
      state={query.data}
      loading={query.isLoading}
      error={query.isError}
      refetch={() => void query.refetch()}
      clientName={clientName}
      recordId={recordId}
      upload={(file, version) => upload.mutateAsync({ file, version })}
      uploading={upload.isPending}
    />
  );
}
