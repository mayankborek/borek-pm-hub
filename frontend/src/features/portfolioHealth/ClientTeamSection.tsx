import { useState } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill, type Tone } from '@/shared/ui/Pill';
import { useBoards, type BlockerStatus, type ClientStatus, type ProjectRef } from './portfolioHealthApi';

const CLIENT: Record<ClientStatus, { label: string; tone: Tone }> = {
  happy: { label: 'Happy', tone: 'track' },
  neutral: { label: 'Neutral', tone: 'progress' },
  at_risk: { label: 'At risk', tone: 'risk' },
  unknown: { label: 'Unknown', tone: 'neutral' },
};
const BLOCKER: Record<BlockerStatus, { label: string; tone: Tone }> = {
  no_blockers: { label: 'No blockers', tone: 'track' },
  to_discuss: { label: 'To discuss', tone: 'progress' },
  blocker: { label: 'Blocker', tone: 'blocked' },
  resolved: { label: 'Resolved', tone: 'neutral' },
};

type Filter = 'all' | 'attention' | 'client_risk' | 'team_blocker';
const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'attention', label: 'Needs attention' },
  { key: 'client_risk', label: 'Client at risk' },
  { key: 'team_blocker', label: 'Team blocked' },
];

type Board = ReturnType<typeof useBoards>[number];

const clientRisk = (b: Board) => b.client.data?.client_status === 'at_risk';
const teamBlocked = (b: Board) => b.team.data?.blocker_status === 'blocker' || !!b.team.data?.no_developer;
const match = (b: Board, f: Filter) => (f === 'all' ? true : f === 'attention' ? clientRisk(b) || teamBlocked(b) : f === 'client_risk' ? clientRisk(b) : teamBlocked(b));

/** Client & Team Management: the client status and the team blocker board of every project (read-only; the lead PM edits them in the table below). */
export function ClientTeamSection({ projects }: { projects: ProjectRef[] }) {
  const { t } = usePrefs();
  const [filter, setFilter] = useState<Filter>('all');
  const boards = useBoards(projects.map((p) => p.id));
  if (projects.length === 0) return null;

  const rows = projects.map((project, i) => ({ project, board: boards[i] }));
  const shown = rows.filter((r) => match(r.board, filter));

  return (
    <div className="ph-card">
      <h3>{t('Client & Team Management')}</h3>

      <div className="ph-kpis">
        <Kpi label={t('Clients at risk')} value={rows.filter((r) => clientRisk(r.board)).length} />
        <Kpi label={t('Open blockers')} value={rows.filter((r) => r.board.team.data?.blocker_status === 'blocker').length} />
        <Kpi label={t('Projects without a developer')} value={rows.filter((r) => r.board.team.data?.no_developer).length} />
        <Kpi label={t('Projects needing attention')} value={rows.filter((r) => match(r.board, 'attention')).length} />
      </div>

      <div className="ph-bar">
        <div className="ph-tabs" role="tablist" aria-label={t('Filter by status')}>
          {FILTERS.map((f) => (
            <button key={f.key} type="button" role="tab" aria-selected={filter === f.key} className={filter === f.key ? 'on' : undefined} onClick={() => setFilter(f.key)}>
              {t(f.label)} <span>{rows.filter((r) => match(r.board, f.key)).length}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="ph-scroll">
        <table className="ph-table">
          <thead>
            <tr>
              <th>{t('Project')}</th>
              <th>{t('Client management')}</th>
              <th>{t('Team management')}</th>
            </tr>
          </thead>
          <tbody>
            {shown.map(({ project, board }) => {
              const client = board.client.data;
              const team = board.team.data;
              return (
                <tr key={project.id}>
                  <td>
                    <strong className="ph-name">{project.name}</strong>
                    <span className="ph-sub">{project.code}</span>
                  </td>
                  {client && team ? (
                    <>
                      <td>
                        <div className="ph-status">
                          <Pill tone={CLIENT[client.client_status].tone}>{t(CLIENT[client.client_status].label)}</Pill>
                          <span className={client.client_reason ? 'ph-note' : 'ph-note ph-sub'}>{client.client_reason || t('No reason given')}</span>
                        </div>
                      </td>
                      <td>
                        <div className="ph-status">
                          <strong className="ph-name">{t(team.members.length === 1 ? '{n} member' : '{n} members', { n: team.members.length })}</strong>
                          {team.no_developer && <Pill tone="risk">{t('No developer')}</Pill>}
                          <Pill tone={BLOCKER[team.blocker_status].tone}>{t(BLOCKER[team.blocker_status].label)}</Pill>
                          {team.blocker_note && <span className="ph-note">{team.blocker_note}</span>}
                        </div>
                      </td>
                    </>
                  ) : (
                    <td colSpan={2} className="ph-sub">
                      {board.client.isError || board.team.isError ? t('No access to this status board.') : t('Loading…')}
                    </td>
                  )}
                </tr>
              );
            })}
            {shown.length === 0 && (
              <tr><td colSpan={3} className="ph-sub">{t('Nothing matches this filter.')}</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Kpi({ label, value }: { label: string; value: number }) {
  return (
    <div className="ph-kpi">
      <span className="ph-sub">{label}</span>
      <strong className={value > 0 ? 'ph-kpi-warn' : undefined}>{value}</strong>
    </div>
  );
}
