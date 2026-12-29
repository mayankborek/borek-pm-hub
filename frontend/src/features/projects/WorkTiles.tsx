import { usePrefs } from '@/shared/prefs/PrefsContext';
import '@/shared/ui/cardLink.css';
import '@/features/tasks/myWork.css';
import './projectOverview.css';
import type { TaskStats } from './taskStatsApi';

/** What the project overview's task list shows; each number card opens one of these. */
export type WorkView = 'open' | 'overdue' | 'blocked' | 'week';

export const EMPTY_VIEW: Record<WorkView, string> = {
  open: 'No open tasks',
  overdue: 'Nothing is overdue',
  blocked: 'Nothing is blocked right now.',
  week: 'Nothing is due this week',
};

/** The options of the dropdown above the list: view, label, count. */
export const workViews = (stats: TaskStats): [WorkView, string, number][] => [
  ['open', 'Open', stats.open],
  ['overdue', 'Overdue', stats.overdue],
  ['blocked', 'Blocked', stats.blocked],
  ['week', 'Due this week', stats.due_this_week],
];

/** Sunday of the week `today` is in, as the server counts "due this week". */
function sundayOf(today: string): string {
  const d = new Date(`${today}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + ((7 - d.getUTCDay()) % 7));
  return d.toISOString().slice(0, 10);
}

/** Whether a task belongs to a view, by the same rules as the server's counts on the cards (backlog counts as open). */
export function inWorkView(view: WorkView, category: string | undefined, due: string | null | undefined, today: string): boolean {
  if (category === 'done') return false;
  if (view === 'blocked') return category === 'blocked';
  if (view === 'overdue') return !!due && due < today;
  if (view === 'week') return !!due && due >= today && due <= sundayOf(today);
  return true;
}

/** The four number cards. With `onView` a click anywhere on a card shows its tasks in the list below. */
export function WorkTiles({ stats, view, onView }: { stats: TaskStats; view?: WorkView; onView?: (view: WorkView) => void }) {
  const { t } = usePrefs();
  const tiles: { view: WorkView; label: string; value: number; tone?: string }[] = [
    { view: 'open', label: 'Open tasks', value: stats.open },
    { view: 'overdue', label: 'Overdue', value: stats.overdue, tone: 'late' },
    { view: 'blocked', label: 'Blocked', value: stats.blocked },
    { view: 'week', label: 'Due this week', value: stats.due_this_week },
  ];
  return (
    <dl className="workdesk-summary" aria-label={t('Work summary')}>
      {tiles.map((tile) => (
        <div className={onView && 'card-link-area'} key={tile.view}>
          <dt>{onView ? <button type="button" className="card-link-cover" aria-pressed={view === tile.view} onClick={() => onView(tile.view)}>{t(tile.label)}</button> : t(tile.label)}</dt>
          <dd className={tile.value ? tile.tone : undefined}>{tile.value}</dd>
        </div>
      ))}
    </dl>
  );
}
