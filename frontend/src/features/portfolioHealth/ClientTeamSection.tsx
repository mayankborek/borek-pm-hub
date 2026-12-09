import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill, type Tone } from '@/shared/ui/Pill';
import { type BlockerStatus, type ClientStatus, type ProjectRef, type useBoards } from './portfolioHealthApi';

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
 * Read-only overview of every project the role can see. Internal projects have no client, so `showClient` is off for them.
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
