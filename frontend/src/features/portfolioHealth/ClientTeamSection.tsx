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
  type HealthRow,
} from './portfolioHealthApi';
import { Fold } from './Fold';
import { EditDialog } from './PortfolioHealthPage';
import { ProjectName } from './ProjectName';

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

const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join('');

/** "Updated 8 Dec by Rina Dermaku" / "Never updated", plus "Out of date" when the part is stale (never saved or 14+ days). */
function Stamp({ at, by, stale }: { at: string | null; by: { name: string } | null; stale: boolean }) {
  const { t, lang } = usePrefs();
  const when = at ? new Date(at).toLocaleDateString(lang, { day: 'numeric', month: 'short' }) : null;
  return (
    <span className="ph-sub">
      {when ? t('Updated {date} by {name}', { date: when, name: by?.name ?? t('someone') }) : t('Never updated')}
      {stale && <span className="ph-stale">{t('Out of date')}</span>}
    </span>
  );
}

/**
 * Client & Team Management from the overview rows (GET /portfolio-health): how happy each client is, and who is on each
 * project with any blocker the team raised. Only the lead PM edits (`can_edit` per row). Internal projects have no client,
 * so `showClient` is off for them.
 */
export function ClientTeamSection({ rows, showClient = true }: { rows: HealthRow[]; showClient?: boolean }) {
  const { t } = usePrefs();
  if (rows.length === 0) return null;
  // Internal projects have no client.
  const clients = rows.filter((r) => r.project_type === 'external');

  return (
    <>
      {showClient && clients.length > 0 && (
        <Fold title={t('Client management')} count={t(clients.length === 1 ? '{n} project' : '{n} projects', { n: clients.length })}>
          <p className="ph-card-sub">{t('How happy each client is right now: Happy, Neutral or At risk, with the reason.')}</p>
          <ul className="ph-clients">
            {clients.map((row) => (
              <li key={row.project_id} className="ph-client" title={row.name}>
                <strong className="ph-name">{row.client_organisation?.name ?? row.name}</strong>
                <span className="ph-sub"><ProjectName id={row.project_id} name={row.name} /></span>
                <Pill tone={CLIENT_STATUS[row.client.status].tone}>{CLIENT_STATUS[row.client.status].label}</Pill>
                <span className="ph-reason">{row.client.reason || t('No reason given')}</span>
                <Stamp at={row.client.updated_at} by={row.client.updated_by} stale={row.client.stale} />
                {row.can_edit && <ClientEdit row={row} />}
              </li>
            ))}
          </ul>
        </Fold>
      )}

      <Fold title={t('Team management')} count={t(rows.length === 1 ? '{n} project' : '{n} projects', { n: rows.length })}>
        <p className="ph-card-sub">{t('Who is on each project, and any blocker the team raised or anything to discuss with management.')}</p>
        <ul className="ph-teams">
          {rows.map((row) => {
            const team = row.team;
            return (
              <li key={row.project_id} className="ph-team">
                <header>
                  <strong className="ph-name"><ProjectName id={row.project_id} name={row.name} /></strong>
                  <Pill tone={BLOCKER_STATUS[team.blocker_status].tone}>{BLOCKER_STATUS[team.blocker_status].label}</Pill>
                </header>
                {team.no_developer && row.status === 'active' && <span className="ph-flag">{t('No developer')}</span>}
                {team.members.length > 0 ? (
                  <ul className="ph-chips">
                    {team.members.map((m) => (
                      <li key={m.id} className="ph-chip" title={m.project_role}>
                        <span className="ph-ava" aria-hidden="true">{initials(m.name)}</span>
                        <span>{m.name}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <span className="ph-sub">{t('No members yet')}</span>
                )}
                {team.blocker_note && <p className="ph-team-note">{team.blocker_note}</p>}
                <Stamp at={team.updated_at} by={team.updated_by} stale={team.stale} />
                {row.can_edit && <TeamEdit row={row} />}
              </li>
            );
          })}
        </ul>
      </Fold>
    </>
  );
}

function ClientEdit({ row }: { row: HealthRow }) {
  const { t } = usePrefs();
  const [editing, setEditing] = useState(false);
  return (
    <>
      <button type="button" className="ph-edit" onClick={() => setEditing(true)}>{t('Update client status')}</button>
      {editing && <ClientStatusDialog row={row} onClose={() => setEditing(false)} />}
    </>
  );
}

function TeamEdit({ row }: { row: HealthRow }) {
  const { t } = usePrefs();
  const [editing, setEditing] = useState(false);
  return (
    <>
      <button type="button" className="ph-edit" onClick={() => setEditing(true)}>{t('Update blockers')}</button>
      {editing && <TeamBlockerDialog row={row} onClose={() => setEditing(false)} />}
    </>
  );
}

function ClientStatusDialog({ row, onClose }: { row: HealthRow; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const save = useSaveClientStatus(row.project_id);
  const [status, setStatus] = useState<ClientStatus>(row.client.status);
  const [reason, setReason] = useState(row.client.reason ?? '');
  const [error, setError] = useState('');

  // `row.board_version` is read at submit time: after a 409 the overview is read again and a second try uses the new one.
  const submit = () =>
    save.mutate(
      { version: row.board_version, input: { client_status: status, client_reason: reason.trim() || null } },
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

function TeamBlockerDialog({ row, onClose }: { row: HealthRow; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const save = useSaveTeamBlocker(row.project_id);
  const [status, setStatus] = useState<BlockerStatus>(row.team.blocker_status);
  const [note, setNote] = useState(row.team.blocker_note ?? '');
  const [error, setError] = useState('');

  const submit = () =>
    save.mutate(
      { version: row.board_version, input: { blocker_status: status, blocker_note: note.trim() || null } },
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
