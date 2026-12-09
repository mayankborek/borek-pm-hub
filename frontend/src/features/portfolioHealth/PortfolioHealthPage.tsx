import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { useAuth } from '@/features/auth/AuthContext';
import { parseApiError } from '@/features/projects/projectsApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill, type Tone } from '@/shared/ui/Pill';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import {
  MAX_BLOCKER_NOTE,
  MAX_CLIENT_REASON,
  useBoards,
  useRoadmap,
  useSaveClientStatus,
  useSaveTeamBlocker,
  type BlockerStatus,
  type ClientStatus,
  type ClientStatusData,
  type ProjectRef,
  type TeamBlockerData,
} from './portfolioHealthApi';
import { AttentionSection } from './AttentionSection';
import { ClientTeamSection } from './ClientTeamSection';
import './portfolioHealth.css';

const CLIENT_STATUS: Record<ClientStatus, { label: string; tone: Tone }> = {
  happy: { label: 'Happy', tone: 'track' },
  neutral: { label: 'Neutral', tone: 'progress' },
  at_risk: { label: 'At risk', tone: 'risk' },
  unknown: { label: 'Unknown', tone: 'neutral' },
};
const BLOCKER_STATUS: Record<BlockerStatus, { label: string; tone: Tone }> = {
  no_blockers: { label: 'No blockers', tone: 'track' },
  to_discuss: { label: 'To discuss', tone: 'progress' },
  blocker: { label: 'Blocker', tone: 'blocked' },
  resolved: { label: 'Resolved', tone: 'neutral' },
};

type Filter = 'all' | 'at_risk' | 'blocker' | 'no_developer' | 'stale';
const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'at_risk', label: 'Client at risk' },
  { key: 'blocker', label: 'Blockers' },
  { key: 'no_developer', label: 'No developer' },
  { key: 'stale', label: 'Stale' },
];

type Board = ReturnType<typeof useBoards>[number];
interface Row {
  project: ProjectRef;
  board: Board;
}

const matchesFilter = (b: Board, f: Filter) => {
  const c = b.client.data;
  const t = b.team.data;
  if (f === 'all') return true;
  if (f === 'at_risk') return c?.client_status === 'at_risk';
  if (f === 'blocker') return t?.blocker_status === 'blocker';
  if (f === 'no_developer') return !!t?.no_developer;
  return !!c?.stale || !!t?.stale;
};

/**
 * Portfolio Health tab, shared by the PM, Manager and Account Manager shells (each mounts it at its own URL).
 * One row per project with its client status and blockers. Only the PM who leads a project edits its board:
 * the server says so per project (`can_edit`), so everyone else sees it read-only.
 */
export function PortfolioHealthPage() {
  const { user } = useAuth();
  const { t } = usePrefs();
  // The roadmap lists exactly the projects this role may see (Manager all, Account Manager their clients', PM the ones they lead).
  const projects = useRoadmap();
  const items = useMemo<ProjectRef[]>(() => (projects.data?.projects ?? []).map((l) => ({ id: l.project_id, code: l.code, name: l.name })), [projects.data]);
  const boards = useBoards(items.map((p) => p.id));
  const [filter, setFilter] = useState<Filter>('all');
  const [q, setQ] = useState('');

  if (!user) return null;
  if (projects.isError) return <ErrorState title="We couldn’t load the projects" onRetry={() => void projects.refetch()} />;
  if (!projects.data) return <LoadingState title="Loading portfolio health" />;

  const needle = q.trim().toLowerCase();
  const rows: Row[] = items
    .map((project, i) => ({ project, board: boards[i] }))
    .filter((r) => !needle || `${r.project.code} ${r.project.name}`.toLowerCase().includes(needle));
  const count = (f: Filter) => rows.filter((r) => matchesFilter(r.board, f)).length;
  const shown = rows.filter((r) => matchesFilter(r.board, filter));

  return (
    <section className="ph">
      <div className="ph-head">
        <h1 className="page-title">{t('Portfolio Health')}</h1>
        <p className="page-desc">{t('Client sentiment, blockers and team coverage across your projects.')}</p>
      </div>

      <AttentionSection projects={items} />
      <ClientTeamSection projects={items} />

      <div className="ph-card">
        <h3>
          {t('Project health')} <small>{t('{n} projects', { n: items.length })}</small>
        </h3>
        <div className="ph-bar">
          <div className="ph-tabs" role="tablist" aria-label={t('Filter projects')}>
            {FILTERS.map((f) => (
              <button key={f.key} type="button" role="tab" aria-selected={filter === f.key} className={filter === f.key ? 'on' : undefined} onClick={() => setFilter(f.key)}>
                {t(f.label)} <span>{count(f.key)}</span>
              </button>
            ))}
          </div>
          <input type="search" className="input ph-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Search by name or code')} aria-label={t('Search projects')} />
        </div>

        {items.length === 0 ? (
          <EmptyState title="No projects yet" />
        ) : shown.length === 0 ? (
          <EmptyState title="Nothing matches" text="Choose another filter or search." />
        ) : (
          <div className="ph-scroll">
            <table className="ph-table">
              <thead>
                <tr>
                  <th>{t('Project')}</th>
                  <th>{t('Client status')}</th>
                  <th>{t('Blockers')}</th>
                  <th>{t('Team')}</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <ProjectRow key={r.project.id} row={r} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}

function ProjectRow({ row }: { row: Row }) {
  const { t } = usePrefs();
  const { project, board } = row;
  const client = board.client.data;
  const team = board.team.data;
  const failed = board.client.isError || board.team.isError;
  return (
    <tr>
      <td>
        <strong className="ph-name">{project.name}</strong>
        <span className="ph-sub">{project.code}</span>
      </td>
      {client && team ? (
        <>
          <ClientCell projectId={project.id} data={client} />
          <BlockerCell projectId={project.id} data={team} />
          <td>
            <strong className="ph-name">{t(team.members.length === 1 ? '{n} member' : '{n} members', { n: team.members.length })}</strong>
            {team.no_developer ? <Pill tone="risk">No developer</Pill> : <span className="ph-sub">{t('Developer assigned')}</span>}
          </td>
        </>
      ) : (
        <td colSpan={3} className="ph-sub">
          {failed ? t('No access to this status board.') : t('Loading…')}
        </td>
      )}
    </tr>
  );
}

function Stamp({ at, by, stale }: { at: string | null; by: string | null; stale: boolean }) {
  const { t } = usePrefs();
  return (
    <span className="ph-sub">
      {at ? t('Updated {date} by {name}', { date: new Date(at).toLocaleDateString(), name: by ?? '' }) : t('Never updated')}
      {stale && <b className="ph-stale">{t('Stale')}</b>}
    </span>
  );
}

function StatusCell({ pill, text, empty, stamp, canEdit, editLabel, onEdit }: { pill: ReactNode; text: string | null; empty: string; stamp: ReactNode; canEdit: boolean; editLabel: string; onEdit: () => void }) {
  const { t } = usePrefs();
  return (
    <td>
      <div className="ph-status">
        {pill}
        <span className={text ? 'ph-note' : 'ph-note ph-sub'}>{text || t(empty)}</span>
        {stamp}
        {canEdit && (
          <button type="button" className="ph-edit" onClick={onEdit}>
            {t(editLabel)}
          </button>
        )}
      </div>
    </td>
  );
}

function ClientCell({ projectId, data }: { projectId: string; data: ClientStatusData }) {
  const [editing, setEditing] = useState(false);
  const { label, tone } = CLIENT_STATUS[data.client_status];
  return (
    <>
      <StatusCell
        pill={<Pill tone={tone}>{label}</Pill>}
        text={data.client_reason}
        empty="No reason given"
        stamp={<Stamp at={data.updated_at} by={data.updated_by?.name ?? null} stale={data.stale} />}
        canEdit={data.can_edit}
        editLabel="Update client status"
        onEdit={() => setEditing(true)}
      />
      {editing && <ClientStatusDialog projectId={projectId} data={data} onClose={() => setEditing(false)} />}
    </>
  );
}

function BlockerCell({ projectId, data }: { projectId: string; data: TeamBlockerData }) {
  const [editing, setEditing] = useState(false);
  const { label, tone } = BLOCKER_STATUS[data.blocker_status];
  return (
    <>
      <StatusCell
        pill={<Pill tone={tone}>{label}</Pill>}
        text={data.blocker_note}
        empty="No note"
        stamp={<Stamp at={data.updated_at} by={data.updated_by?.name ?? null} stale={data.stale} />}
        canEdit={data.can_edit}
        editLabel="Update blockers"
        onEdit={() => setEditing(true)}
      />
      {editing && <TeamBlockerDialog projectId={projectId} data={data} onClose={() => setEditing(false)} />}
    </>
  );
}

export function EditDialog({ title, error, busy, onSubmit, onClose, children }: { title: string; error: string; busy: boolean; onSubmit: () => void; onClose: () => void; children: ReactNode }) {
  const { t } = usePrefs();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit();
  };
  return (
    <div className="ph-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <form className="ph-dialog" role="dialog" aria-modal="true" aria-labelledby="ph-dlg-title" onSubmit={submit} noValidate>
        <header>
          <h3 id="ph-dlg-title">{t(title)}</h3>
          <button type="button" aria-label={t('Close')} onClick={onClose}>×</button>
        </header>
        {error && <div className="form-alert" role="alert">{error}</div>}
        {children}
        <footer>
          <button type="button" className="btn secondary" onClick={onClose}>{t('Cancel')}</button>
          <button type="submit" className="btn" disabled={busy}>{t(busy ? 'Saving…' : 'Save')}</button>
        </footer>
      </form>
    </div>
  );
}

function ClientStatusDialog({ projectId, data, onClose }: { projectId: string; data: ClientStatusData; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const save = useSaveClientStatus(projectId);
  const [status, setStatus] = useState<ClientStatus>(data.client_status);
  const [reason, setReason] = useState(data.client_reason ?? '');
  const [error, setError] = useState('');

  // `data.version` is read at submit time: after a 409 the board is read again and a second try uses the new one.
  const submit = () =>
    save.mutate(
      { version: data.version, input: { client_status: status, client_reason: reason.trim() || null } },
      {
        onSuccess: () => {
          toast.success(t('Client status saved'));
          onClose();
        },
        onError: (err) => setError(parseApiError(err).message),
      },
    );

  return (
    <EditDialog title="Update client status" error={error} busy={save.isPending} onSubmit={submit} onClose={onClose}>
      <div className="field">
        <label htmlFor="ph-client-status">{t('Status')}</label>
        <select id="ph-client-status" className="input" value={status} onChange={(e) => setStatus(e.target.value as ClientStatus)}>
          {(Object.keys(CLIENT_STATUS) as ClientStatus[]).map((s) => (
            <option key={s} value={s}>{t(CLIENT_STATUS[s].label)}</option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="ph-client-reason">{t('Reason')}</label>
        <textarea id="ph-client-reason" className="input" rows={3} maxLength={MAX_CLIENT_REASON} value={reason} onChange={(e) => setReason(e.target.value)} />
        <small className="ph-sub">{reason.length}/{MAX_CLIENT_REASON}</small>
      </div>
    </EditDialog>
  );
}

function TeamBlockerDialog({ projectId, data, onClose }: { projectId: string; data: TeamBlockerData; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const save = useSaveTeamBlocker(projectId);
  const [status, setStatus] = useState<BlockerStatus>(data.blocker_status);
  const [note, setNote] = useState(data.blocker_note ?? '');
  const [error, setError] = useState('');

  const submit = () =>
    save.mutate(
      { version: data.version, input: { blocker_status: status, blocker_note: note.trim() || null } },
      {
        onSuccess: () => {
          toast.success(t('Blocker status saved'));
          onClose();
        },
        onError: (err) => setError(parseApiError(err).message),
      },
    );

  return (
    <EditDialog title="Update blockers" error={error} busy={save.isPending} onSubmit={submit} onClose={onClose}>
      <div className="field">
        <label htmlFor="ph-blocker-status">{t('Status')}</label>
        <select id="ph-blocker-status" className="input" value={status} onChange={(e) => setStatus(e.target.value as BlockerStatus)}>
          {(Object.keys(BLOCKER_STATUS) as BlockerStatus[]).map((s) => (
            <option key={s} value={s}>{t(BLOCKER_STATUS[s].label)}</option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="ph-blocker-note">{t('Note')}</label>
        <textarea id="ph-blocker-note" className="input" rows={4} maxLength={MAX_BLOCKER_NOTE} value={note} onChange={(e) => setNote(e.target.value)} />
        <small className="ph-sub">{note.length}/{MAX_BLOCKER_NOTE}</small>
      </div>
    </EditDialog>
  );
}
