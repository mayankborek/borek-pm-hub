import { usePrefs } from '@/shared/prefs/PrefsContext';
import { HEALTH_LABEL } from '@/features/client/labels';
import type { ClientHealth, ClientProject } from '@/features/client/types';

const HEALTH_TONE: Record<ClientHealth, string> = { on_track: 'done', at_risk: 'warn', off_track: 'blocked' };

/** Health from the newest published status report. */
export function HealthChip({ health }: { health: ClientHealth | null }) {
  const { t } = usePrefs();
  return <span className={`workdesk-status${health ? ` is-${HEALTH_TONE[health]}` : ''}`}><i aria-hidden="true" />{t(HEALTH_LABEL[health ?? 'none'])}</span>;
}

/** FE-58: the server's task counts, not the published status-report progress. */
export function TaskProgress({ p }: { p: ClientProject }) {
  const { t } = usePrefs();
  const stats = p.taskStats;
  const percent = stats?.progress_percent ?? null;
  return (
    <span className="pm-desk-progress" title={stats?.total ? t('{done} of {total} tasks complete', { done: stats.completed, total: stats.total }) : t('No eligible tasks planned yet')}>
      <span role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent ?? undefined} aria-label={t('{name} completion', { name: p.name })}><i style={{ width: `${percent ?? 0}%` }} /></span>
      {percent === null ? '—' : `${percent}%`}
    </span>
  );
}
