import { useState } from 'react';
import type { Project } from '@/features/projects/types';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill, type Tone } from '@/shared/ui/Pill';

/** MOCK DATA: no backend yet. Replace `mockPulse` with a real query once the satisfaction/happiness endpoint exists. */
type Level = 'high' | 'medium' | 'low';

interface Concern {
  who: 'client' | 'team';
  text: string;
}
interface Pulse {
  clientScore: number; // 1-5
  teamScore: number; // 1-5
  feedback: string;
  feedbackBy: string;
  feedbackAt: string;
  concerns: Concern[];
}

const MOCK: Pulse[] = [
  { clientScore: 4.6, teamScore: 4.4, feedback: 'Very happy with the weekly demos and the pace of delivery.', feedbackBy: 'Client sponsor', feedbackAt: '2026-12-03', concerns: [] },
  { clientScore: 3.4, teamScore: 3.9, feedback: 'Reporting is clear, but we would like earlier notice on scope changes.', feedbackBy: 'Client PM', feedbackAt: '2026-11-28', concerns: [{ who: 'client', text: 'Scope change notices arriving too late' }] },
  { clientScore: 2.3, teamScore: 2.8, feedback: 'Two milestones slipped and we were not warned in advance.', feedbackBy: 'Client sponsor', feedbackAt: '2026-12-01', concerns: [{ who: 'client', text: 'Repeated milestone slippage' }, { who: 'team', text: 'Sustained overtime for 3 weeks' }] },
  { clientScore: 4.1, teamScore: 2.9, feedback: 'Good quality. Happy to continue.', feedbackBy: 'Client lead', feedbackAt: '2026-11-20', concerns: [{ who: 'team', text: 'Team reports unclear priorities' }] },
  { clientScore: 3.8, teamScore: 4.2, feedback: 'Communication has improved since the last review.', feedbackBy: 'Client PM', feedbackAt: '2026-12-05', concerns: [] },
];

const levelOf = (score: number): Level => (score >= 4 ? 'high' : score >= 3 ? 'medium' : 'low');
const LEVEL: Record<Level, { label: string; tone: Tone }> = {
  high: { label: 'High', tone: 'track' },
  medium: { label: 'Medium', tone: 'progress' },
  low: { label: 'Low', tone: 'risk' },
};

type Filter = 'all' | 'attention' | 'client_low' | 'team_low';
const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'attention', label: 'Needs attention' },
  { key: 'client_low', label: 'Client low' },
  { key: 'team_low', label: 'Team low' },
];

interface Row {
  project: Project;
  pulse: Pulse;
  attention: boolean;
}

const average = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0);

/** Client & Team Management: satisfaction, feedback and concerns per project. Mock data until the backend exists. */
export function ClientTeamSection({ projects }: { projects: Project[] }) {
  const { t } = usePrefs();
  const [filter, setFilter] = useState<Filter>('all');

  const rows: Row[] = projects.map((project, i) => {
    const pulse = MOCK[i % MOCK.length];
    const attention = levelOf(pulse.clientScore) === 'low' || levelOf(pulse.teamScore) === 'low' || pulse.concerns.length > 0;
    return { project, pulse, attention };
  });
  if (rows.length === 0) return null;

  const match = (r: Row, f: Filter) =>
    f === 'all' ? true : f === 'attention' ? r.attention : f === 'client_low' ? levelOf(r.pulse.clientScore) === 'low' : levelOf(r.pulse.teamScore) === 'low';
  const shown = rows.filter((r) => match(r, filter));
  const openConcerns = rows.reduce((n, r) => n + r.pulse.concerns.length, 0);

  return (
    <div className="ph-card">
      <h3>
        {t('Client & Team Management')} <small>{t('Sample data')}</small>
      </h3>

      <div className="ph-kpis">
        <Kpi label={t('Avg client satisfaction')} value={`${average(rows.map((r) => r.pulse.clientScore)).toFixed(1)} / 5`} />
        <Kpi label={t('Avg team happiness')} value={`${average(rows.map((r) => r.pulse.teamScore)).toFixed(1)} / 5`} />
        <Kpi label={t('Projects needing attention')} value={String(rows.filter((r) => r.attention).length)} warn />
        <Kpi label={t('Open concerns')} value={String(openConcerns)} warn={openConcerns > 0} />
      </div>

      <div className="ph-bar">
        <div className="ph-tabs" role="tablist" aria-label={t('Filter by sentiment')}>
          {FILTERS.map((f) => (
            <button key={f.key} type="button" role="tab" aria-selected={filter === f.key} className={filter === f.key ? 'on' : undefined} onClick={() => setFilter(f.key)}>
              {t(f.label)} <span>{rows.filter((r) => match(r, f.key)).length}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="ph-scroll">
        <table className="ph-table">
          <thead>
            <tr>
              <th>{t('Project')}</th>
              <th>{t('Client satisfaction')}</th>
              <th>{t('Team happiness')}</th>
              <th>{t('Latest feedback')}</th>
              <th>{t('Concerns')}</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.project.id}>
                <td>
                  <strong className="ph-name">{r.project.name}</strong>
                  <span className="ph-sub">{r.project.code}</span>
                </td>
                <td><Score score={r.pulse.clientScore} /></td>
                <td><Score score={r.pulse.teamScore} /></td>
                <td>
                  <p className="ph-note">{r.pulse.feedback}</p>
                  <span className="ph-sub">{r.pulse.feedbackBy} · {new Date(r.pulse.feedbackAt).toLocaleDateString()}</span>
                </td>
                <td>
                  {r.pulse.concerns.length === 0 ? (
                    <span className="ph-sub">{t('None')}</span>
                  ) : (
                    <ul className="ph-concerns">
                      {r.pulse.concerns.map((c) => (
                        <li key={c.text}>
                          <Pill tone={c.who === 'client' ? 'risk' : 'progress'}>{c.who === 'client' ? t('Client') : t('Team')}</Pill> {c.text}
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
              </tr>
            ))}
            {shown.length === 0 && (
              <tr><td colSpan={5} className="ph-sub">{t('Nothing matches this filter.')}</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Kpi({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="ph-kpi">
      <span className="ph-sub">{label}</span>
      <strong className={warn ? 'ph-kpi-warn' : undefined}>{value}</strong>
    </div>
  );
}

function Score({ score }: { score: number }) {
  const { t } = usePrefs();
  const level = LEVEL[levelOf(score)];
  return (
    <div className="ph-status">
      <Pill tone={level.tone}>{t(level.label)}</Pill>
      <span className="ph-sub">{score.toFixed(1)} / 5</span>
    </div>
  );
}
