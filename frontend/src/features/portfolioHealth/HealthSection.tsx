import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill, ProgressBar, type Tone } from '@/shared/ui/Pill';
import type { HealthLevel, HealthReason, HealthRow } from './portfolioHealthApi';
import { ProjectLink, ReportLink } from './ProjectName';

export const LEVEL: Record<HealthLevel, { label: string; tone: Tone }> = {
  needs_intervention: { label: 'Needs intervention', tone: 'blocked' },
  needs_attention: { label: 'Needs attention', tone: 'risk' },
  on_track: { label: 'On track', tone: 'track' },
};

/** Shown next to the code when the project is not active. */
const STATUS: Record<string, string> = { planned: 'Planned', on_hold: 'On hold', completed: 'Completed' };

/** Short chip text per reason (the server sends the codes worst first, with a detail where it matters). */
function reasonText(r: HealthReason, t: (text: string, vars?: Record<string, string | number>) => string) {
  const n = r.detail ?? '';
  switch (r.code) {
    case 'rag_red':
      return t('Status report red');
    case 'rag_amber':
      return t('Status report amber');
    case 'client_at_risk':
      return t('Client at risk');
    case 'blocker':
      return t('Team blocker');
    case 'blocker_to_discuss':
      return t('Blocker to discuss');
    case 'milestone_late':
      return t('{codes} late', { codes: n });
    case 'behind_plan':
      return t('{n} pts behind plan', { n });
    case 'no_developer':
      return t('No developer');
    case 'tasks_past_due':
      return t('{n} tasks past due', { n });
    case 'attention_items_open':
      return t('{n} attention items open', { n });
    case 'client_status_stale':
      return t('Client status out of date');
    case 'blocker_status_stale':
      return t('Blocker status out of date');
  }
}

/**
 * The verdict per project, worst first (GET /portfolio-health): what management looks at first. Each row says why,
 * with the reasons as chips, and the figures behind them: progress against plan, next milestone, tasks, change requests.
 */
export function HealthSection({ rows }: { rows: HealthRow[] }) {
  const { t, lang } = usePrefs();
  if (rows.length === 0) return null;
  const day = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString(lang, { day: 'numeric', month: 'short', timeZone: 'UTC' });

  return (
    <section className="ph-card" aria-labelledby="ph-health-title">
      <h2 id="ph-health-title">{t('Project health')}</h2>
      <p className="ph-card-sub">{t('Worst first. Each project shows why it needs a look and the figures behind it.')}</p>
      <ul className="ph-health">
        {rows.map((row) => {
          const level = LEVEL[row.health.level];
          const gap = row.progress !== null && row.planned_progress !== null ? row.planned_progress - row.progress : null;
          return (
            <li key={row.project_id} className={`ph-hrow ph-${row.health.level}`}>
              <div className="ph-hmain">
                <div className="ph-hhead">
                  <strong className="ph-name">{row.name}</strong>
                  <span className="ph-sub">
                    {row.code}
                    {row.client_organisation ? ` · ${row.client_organisation.name}` : ''}
                    {row.leads.length > 0 ? ` · ${t('Lead')}: ${row.leads.map((l) => l.name).join(', ')}` : ''}
                    {STATUS[row.status] ? ` · ${t(STATUS[row.status])}` : ''}
                  </span>
                </div>
                <Pill tone={level.tone}>{level.label}</Pill>
              </div>
              <div className="ph-acts">
                <ProjectLink id={row.project_id} />
                <ReportLink id={row.project_id} />
              </div>
              {row.health.reasons.length > 0 && (
                <ul className="ph-reasons" aria-label={t('Reasons')}>
                  {row.health.reasons.map((r) => (
                    <li key={r.code} className={`ph-rchip ph-r-${r.level}`}>{reasonText(r, t)}</li>
                  ))}
                </ul>
              )}
              <dl className="ph-facts">
                <div>
                  <dt>{t('Progress')}</dt>
                  <dd>
                    {row.progress === null ? (
                      <span className="ph-sub">{t('No milestones yet')}</span>
                    ) : (
                      <ProgressBar percent={row.progress} label={t('Progress')} />
                    )}
                    {row.planned_progress !== null && (
                      <span className={`ph-sub${gap !== null && gap >= 10 ? ' ph-behind' : ''}`}>
                        {t('Planned by today: {n}%', { n: row.planned_progress })}
                      </span>
                    )}
                  </dd>
                </div>
                <div>
                  <dt>{t('Next milestone')}</dt>
                  <dd>
                    {row.next_milestone ? (
                      <>
                        <span>{row.next_milestone.code} {row.next_milestone.name}</span>
                        <span className={`ph-sub${row.next_milestone.state === 'late' ? ' ph-behind' : ''}`}>
                          {t('Due {date}', { date: day(row.next_milestone.due_date) })}
                          {row.late_milestones > 0 ? ` · ${t('{n} late', { n: row.late_milestones })}` : ''}
                        </span>
                      </>
                    ) : (
                      <span className="ph-sub">{t('None open')}</span>
                    )}
                  </dd>
                </div>
                <div>
                  <dt>{t('Tasks')}</dt>
                  <dd>
                    <span>{t('{n} open', { n: row.tasks.open })}</span>
                    <span className="ph-sub">
                      {t('{a} on hold · {b} past due', { a: row.tasks.on_hold, b: row.tasks.past_due })}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt>{t('Change requests')}</dt>
                  <dd>
                    <span>{t('{n} waiting', { n: row.change_requests_waiting })}</span>
                    {row.current_phase && <span className="ph-sub">{t('Phase: {name}', { name: row.current_phase.name })}</span>}
                  </dd>
                </div>
              </dl>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
