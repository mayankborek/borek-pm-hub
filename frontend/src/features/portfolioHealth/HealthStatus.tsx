import { usePrefs } from '@/shared/prefs/PrefsContext';
import type { HealthLevel, HealthReason, HealthRow } from './portfolioHealthApi';
import { dayNumber } from './weeks';

const LEVEL: Record<HealthLevel, string> = { needs_intervention: 'Needs intervention', needs_attention: 'Needs attention', on_track: 'On track' };

/** Short text per reason (the server sends the codes worst first, with a detail where it matters). */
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

const SHAPE: Record<HealthLevel, { body: string; sign: string }> = {
  needs_intervention: { body: 'M4.6 1h4.8L13 4.6v4.8L9.4 13H4.6L1 9.4V4.6z', sign: 'M7 4v3.5M7 9.8v.1' },
  needs_attention: { body: 'M7 1.2 13.2 12.5H.8z', sign: 'M7 5.5v3M7 10.5v.1' },
  on_track: { body: 'M7 .8a6.2 6.2 0 1 1 0 12.4A6.2 6.2 0 0 1 7 .8z', sign: 'm4.3 7.2 1.9 1.9 3.6-3.9' },
};

/** The verdict as a small sign with its name, or with `reason` in its place; every level has its own shape, so it never depends on colour alone. */
export function HealthStatus({ level, reason }: { level: HealthLevel; reason?: string }) {
  const { t } = usePrefs();
  return (
    <span className={`rm-status ${level}`}>
      <svg viewBox="0 0 14 14" aria-hidden="true">
        <path className="body" d={SHAPE[level].body} />
        <path className="sign" d={SHAPE[level].sign} />
      </svg>
      {reason ? <span><span className="ph-sr">{t(LEVEL[level])}: </span>{reason}</span> : t(LEVEL[level])}
    </span>
  );
}

/** One short line for the most important reason behind the verdict. */
export function useWhy() {
  const { t } = usePrefs();
  return (row: HealthRow, today: string) => {
    const reason = row.health.reasons[0];
    if (!reason) return t('Nothing needs a look');
    const next = row.next_milestone;
    if (reason.code === 'milestone_late' && next?.state === 'late') {
      const days = dayNumber(today) - dayNumber(next.due_date);
      return t(days === 1 ? '{name} is {n} day late' : '{name} is {n} days late', { name: next.name, n: days });
    }
    return reasonText(reason, t);
  };
}

/** "35% done, 52% planned by today"; without a plan only the done share. Null progress = no tasks. */
export function useProgressText() {
  const { t } = usePrefs();
  return (row: HealthRow) => {
    if (row.progress === null) return t('No tasks yet');
    return row.planned_progress === null
      ? t('{a}% done', { a: row.progress })
      : t('{a}% done, {b}% planned by today', { a: row.progress, b: row.planned_progress });
  };
}
