import { useState } from 'react';
import { parseApiError } from '@/features/projects/projectsApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill, type Tone } from '@/shared/ui/Pill';
import { useToast } from '@/shared/ui/Toast';
import {
  MAX_BLOCKER_NOTE,
  MAX_CLIENT_REASON,
  useSaveClientStatus,
  useSaveTeamBlocker,
  type BlockerStatus,
  type ClientStatus,
  type ClientStatusData,
  type ProjectRef,
  type TeamBlockerData,
  type useBoards,
} from './portfolioHealthApi';
import { EditDialog } from './PortfolioHealthPage';

export const CLIENT_STATUS: Record<ClientStatus, { label: string; tone: Tone }> = {
  happy: { label: 'Happy', tone: 'track' },
  neutral: { label: 'Neutral', tone: 'progress' },
  at_risk: { label: 'At risk', tone: 'risk' },
  unknown: { label: 'Unknown', tone: 'neutral' },
};
export const BLOCKER_STATUS: Record<BlockerStatus, { label: string; tone: Tone }> = {
  no_blockers: { label: 'No blockers', tone: 'track' },
  to_discuss: { label: 'To discuss', tone: 'progress' },
  blocker: { label: 'Blocker', tone: 'blocked' },
  resolved: { label: 'Resolved', tone: 'neutral' },
};

export type Board = ReturnType<typeof useBoards>[number];
export interface HealthRow {
  project: ProjectRef;
  board: Board;
}

const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join('');

/**
 * Client & Team Management: how happy each client is, and who is on each project with any blocker the team raised.
 * Overview of every project the role can see; the lead PM edits a project's client status and blockers (the server says so per project: `can_edit`). Internal projects have no client, so `showClient` is off for them.
 */
export function ClientTeamSection({ rows, showClient = true }: { rows: HealthRow[]; showClient?: boolean }) {
  const { t } = usePrefs();
  if (rows.length === 0) return null;
  const pending = (b: Board) => (b.client.isError || b.team.isError ? t('No access to this status board.') : t('Loading…'));

  return (
    <>
      {showClient && (
      <section className="ph-card" aria-labelledby="ph-client-title">
        <h2 id="ph-client-title">{t('Client management')}</h2>
        <p className="ph-card-sub">{t('How happy each client is right now: Happy, Neutral or At risk, with the reason.')}</p>
        <ul className="ph-clients">
          {rows.map(({ project, board }) => {
            const c = board.client.data;
            return (
              <li key={project.id} className="ph-client" title={project.name}>
                <strong className="ph-name">{project.client ?? project.name}</strong>
                {c ? <Pill tone={CLIENT_STATUS[c.client_status].tone}>{CLIENT_STATUS[c.client_status].label}</Pill> : null}
                <span className="ph-reason">{c ? c.client_reason || t('No reason given') : pending(board)}</span>
                {c?.can_edit && <ClientEdit projectId={project.id} data={c} />}
              </li>
            );
          })}
        </ul>
      </section>
      )}

      <section className="ph-card" aria-labelledby="ph-team-title">
        <h2 id="ph-team-title">{t('Team management')}</h2>
        <p className="ph-card-sub">{t('Who is on each project, and any blocker the team raised or anything to discuss with management.')}</p>
        <ul className="ph-teams">
          {rows.map(({ project, board }) => {
            const team = board.team.data;
            return (
              <li key={project.id} className="ph-team">
                <header>
                  <strong className="ph-name">{project.name}</strong>
                  {team ? <Pill tone={BLOCKER_STATUS[team.blocker_status].tone}>{BLOCKER_STATUS[team.blocker_status].label}</Pill> : null}
                  {team?.can_edit && <TeamEdit projectId={project.id} data={team} />}
                </header>
                {team ? (
                  <>
                    {team.no_developer && <span className="ph-flag">{t('No developer')}</span>}
                    {team.members.length > 0 && (
                      <ul className="ph-chips">
                        {team.members.map((m) => (
                          <li key={m.id} className="ph-chip" title={m.project_role}>
                            <span className="ph-ava" aria-hidden="true">{initials(m.name)}</span>
                            <span>{m.name}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                    {team.blocker_note && <p className="ph-team-note">{team.blocker_note}</p>}
                  </>
                ) : (
                  <span className="ph-sub">{pending(board)}</span>
                )}
              </li>
            );
          })}
        </ul>
      </section>
    </>
  );
}

function ClientEdit({ projectId, data }: { projectId: string; data: ClientStatusData }) {
  const { t } = usePrefs();
  const [editing, setEditing] = useState(false);
  return (
    <>
      <button type="button" className="ph-edit" onClick={() => setEditing(true)}>{t('Update client status')}</button>
      {editing && <ClientStatusDialog projectId={projectId} data={data} onClose={() => setEditing(false)} />}
    </>
  );
}

function TeamEdit({ projectId, data }: { projectId: string; data: TeamBlockerData }) {
  const { t } = usePrefs();
  const [editing, setEditing] = useState(false);
  return (
    <>
      <button type="button" className="ph-edit" onClick={() => setEditing(true)}>{t('Update blockers')}</button>
      {editing && <TeamBlockerDialog projectId={projectId} data={data} onClose={() => setEditing(false)} />}
    </>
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
