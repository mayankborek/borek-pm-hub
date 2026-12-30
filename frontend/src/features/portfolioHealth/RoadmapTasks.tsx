import { Link } from 'react-router-dom';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import type { RoadmapTask } from './portfolioHealthApi';
import { useRecordLinks } from './RoadmapDetails';
import { addDays, monthDay } from './weeks';

const ROW = 30;
const STATE: Record<string, string> = { done: 'done', in_progress: 'active', blocked: 'blocked' };
const who = (task: RoadmapTask, t: (s: string) => string) => task.assignee_name ?? t('Unassigned');

/**
 * A project's tasks in the chosen dates, one per line on the same scale as the phases. The name stands in its bar when
 * it fits, else beside it on the roomier side. Tasks without dates have no place on the scale and are listed below.
 */
export function RoadmapTasks({ projectId, tasks, width, at }: { projectId: string; tasks: RoadmapTask[]; width: number; at: (iso: string) => number }) {
  const { t, lang } = usePrefs();
  const links = useRecordLinks(projectId);
  const dated = tasks.filter((x) => x.start_date || x.due_date).sort((a, b) => (a.start_date ?? a.due_date!).localeCompare(b.start_date ?? b.due_date!));
  const undated = tasks.filter((x) => !x.start_date && !x.due_date);

  return (
    <>
      {dated.length > 0 && (
        <div className="rm-tasks" style={{ height: dated.length * ROW }}>
          <ul>
            {dated.map((task, i) => {
              const first = task.start_date ?? task.due_date!;
              const start = Math.min(1, Math.max(0, at(first)));
              // Without a due date a task runs on past the shown dates.
              const end = task.due_date ? Math.min(1, Math.max(start, at(addDays(task.due_date, 1)))) : 1;
              const label = `${task.title}, ${who(task, t)}`;
              const need = label.length * 6.6 + 20;
              const [inside, right, left] = [(end - start) * width, (1 - end) * width, start * width];
              const place = inside >= need || (inside >= right && inside >= left) ? 'in' : right >= need || right >= left ? 'right' : 'left';
              const style = place === 'in' ? { left: start * width, width: inside } : place === 'right' ? { left: end * width, width: right } : { left: 0, width: left };
              const dates = [task.start_date, task.due_date].filter((d): d is string => !!d).map((d) => monthDay(d, lang)).join(' – ');
              const state = STATE[task.status_category ?? ''] ?? 'plan';
              return (
                <li key={task.id} title={`${label}, ${t(task.status ?? '')}, ${dates}`}>
                  <i className={`rm-task ${state}${task.overdue ? ' late' : ''}`} style={{ left: start * width, width: Math.max(6, inside - 3), top: i * ROW + 2 }} />
                  <span className={`rm-tlabel ${place} ${state}`} style={{ ...style, top: i * ROW + 2 }}>
                    <Link {...links.task(task.id)}>{task.title}</Link>
                    <small>{who(task, t)}</small>
                    <span className="ph-sr">, {t(task.status ?? '')}, {dates}{task.overdue ? `, ${t('Overdue')}` : ''}</span>
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {undated.length > 0 && (
        <details className="rm-undated">
          <summary>{t(undated.length === 1 ? '1 task without dates' : '{n} tasks without dates', { n: undated.length })}</summary>
          <ul>
            {undated.map((task) => (
              <li key={task.id}><Link {...links.task(task.id)}>{task.title}</Link> <small>{who(task, t)}, {t(task.status ?? '')}</small></li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
