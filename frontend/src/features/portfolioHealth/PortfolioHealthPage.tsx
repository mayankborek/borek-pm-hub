import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { useAuth } from '@/features/auth/AuthContext';
import { useProjects, parseApiError } from '@/features/projects/projectsApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { Pill, type Tone } from '@/shared/ui/Pill';
import { useToast } from '@/shared/ui/Toast';
import {
  MAX_BLOCKER_NOTE,
  MAX_CLIENT_REASON,
  useClientStatus,
  useSaveClientStatus,
  useSaveTeamBlocker,
  useTeamBlocker,
  type BlockerStatus,
  type ClientStatus,
  type ClientStatusData,
  type TeamBlockerData,
} from './portfolioHealthApi';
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

/**
 * Portfolio Health tab, shared by the PM, Manager and Account Manager shells (each mounts it at its own URL).
 * Only the PM who leads a project edits its board: the server says so per project (`can_edit`), so a PM on
 * someone else's project sees it read-only, like the Manager and Account Manager.
 */
export function PortfolioHealthPage() {
  const { user } = useAuth();
  const { t } = usePrefs();
  const projects = useProjects();
  const [selected, setSelected] = useState('');
  const items = projects.data?.items ?? [];

  useEffect(() => {
    if (!selected && items.length) setSelected(items[0].id);
  }, [items, selected]);

  if (!user) return null;

  return (
    <div className="ph">
      <header className="ph-head">
        <h1 className="ph-title">{t('Portfolio Health')}</h1>
        {items.length > 0 && (
          <label className="ph-picker">
            <span>{t('Project')}</span>
            <select value={selected} onChange={(e) => setSelected(e.target.value)}>
              {items.map((p) => (
                <option key={p.id} value={p.id}>{`${p.code} · ${p.name}`}</option>
              ))}
            </select>
          </label>
        )}
      </header>
      {projects.isLoading ? (
        <LoadingState />
      ) : projects.isError ? (
        <ErrorState title="Could not load projects" onRetry={() => void projects.refetch()} />
      ) : !items.length ? (
        <EmptyState title="No projects yet" />
      ) : (
        selected && <StatusBoard key={selected} projectId={selected} />
      )}
    </div>
  );
}

function StatusBoard({ projectId }: { projectId: string }) {
  const client = useClientStatus(projectId);
  const team = useTeamBlocker(projectId);
  if (client.isLoading || team.isLoading) return <LoadingState />;
  if (client.isError || team.isError || !client.data || !team.data) {
    return (
      <ErrorState
        title="Could not load the status board"
        text="You may not have access to this project's status board."
        onRetry={() => {
          void client.refetch();
          void team.refetch();
        }}
      />
    );
  }
  return (
    <div className="ph-board">
      <ClientStatusCard projectId={projectId} data={client.data} />
      <TeamBlockerCard projectId={projectId} data={team.data} />
    </div>
  );
}

function Stamp({ at, by, stale }: { at: string | null; by: string | null; stale: boolean }) {
  const { t } = usePrefs();
  return (
    <p className="ph-stamp">
      {at ? t('Updated {date} by {name}', { date: new Date(at).toLocaleDateString(), name: by ?? '' }) : t('Never updated')}
      {stale && <Pill tone="risk">Stale</Pill>}
    </p>
  );
}

function Card({ title, canEdit, onEdit, children }: { title: string; canEdit: boolean; onEdit: () => void; children: ReactNode }) {
  const { t } = usePrefs();
  return (
    <section className="ph-card">
      <header>
        <h2>{t(title)}</h2>
        {canEdit && (
          <button type="button" className="btn secondary" onClick={onEdit}>
            {t('Edit')}
          </button>
        )}
      </header>
      {children}
    </section>
  );
}

function ClientStatusCard({ projectId, data }: { projectId: string; data: ClientStatusData }) {
  const { t } = usePrefs();
  const [editing, setEditing] = useState(false);
  const { label, tone } = CLIENT_STATUS[data.client_status];
  return (
    <>
      <Card title="Client status" canEdit={data.can_edit} onEdit={() => setEditing(true)}>
        <Pill tone={tone}>{label}</Pill>
        <p className="ph-text">{data.client_reason || <span className="ph-muted">{t('No reason given')}</span>}</p>
        <Stamp at={data.updated_at} by={data.updated_by?.name ?? null} stale={data.stale} />
      </Card>
      {editing && <ClientStatusDialog projectId={projectId} data={data} onClose={() => setEditing(false)} />}
    </>
  );
}

function TeamBlockerCard({ projectId, data }: { projectId: string; data: TeamBlockerData }) {
  const { t } = usePrefs();
  const [editing, setEditing] = useState(false);
  const { label, tone } = BLOCKER_STATUS[data.blocker_status];
  return (
    <>
      <Card title="Team and blockers" canEdit={data.can_edit} onEdit={() => setEditing(true)}>
        {data.no_developer && (
          <p className="ph-warn" role="status">
            {t('No developer on this project')}
          </p>
        )}
        {data.members.length ? (
          <ul className="ph-members">
            {data.members.map((m) => (
              <li key={m.id}>
                <span>{m.name}</span>
                <span className="ph-muted">{t(m.project_role.replace(/_/g, ' '))}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="ph-muted">{t('No members')}</p>
        )}
        <Pill tone={tone}>{label}</Pill>
        <p className="ph-text">{data.blocker_note || <span className="ph-muted">{t('No note')}</span>}</p>
        <Stamp at={data.updated_at} by={data.updated_by?.name ?? null} stale={data.stale} />
      </Card>
      {editing && <TeamBlockerDialog projectId={projectId} data={data} onClose={() => setEditing(false)} />}
    </>
  );
}

function EditDialog({ title, error, busy, onSubmit, onClose, children }: { title: string; error: string; busy: boolean; onSubmit: () => void; onClose: () => void; children: ReactNode }) {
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
    <EditDialog title="Edit client status" error={error} busy={save.isPending} onSubmit={submit} onClose={onClose}>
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
        <small className="ph-muted">{reason.length}/{MAX_CLIENT_REASON}</small>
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
    <EditDialog title="Edit blocker status" error={error} busy={save.isPending} onSubmit={submit} onClose={onClose}>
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
        <small className="ph-muted">{note.length}/{MAX_BLOCKER_NOTE}</small>
      </div>
    </EditDialog>
  );
}
