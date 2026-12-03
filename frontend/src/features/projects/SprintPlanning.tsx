import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { paths } from '@/app/routes';
import { api, describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { useProjectTasks, emptyFilter, type Task } from '@/features/tasks/tasksApi';
import { formatDate, todayIso } from './projectUi';
import './sprintPlanning.css';

/** Mirrors the fields of backend SprintOut that this page shows. */
export interface Sprint {
  id: string;
  name: string;
  goal: string | null;
  state: 'planned' | 'active' | 'completed';
  start_date: string | null;
  end_date: string | null;
  version: number;
}

export const sprintKey = (projectId: string) => ['projects', 'sprints', projectId] as const;

/** Last day of a sprint that starts on `start` and runs `weeks` weeks (YYYY-MM-DD in, YYYY-MM-DD out). */
function endDate(start: string, weeks: number) {
  const [y, m, d] = start.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d + weeks * 7 - 1)).toISOString().slice(0, 10);
}

/** Create sprint dialog (sprint-planning.html): name, goal, 1 or 2 weeks, start date. Saved as Planned. */
export function CreateSprint({ projectId, nextName, onClose }: { projectId: string; nextName: string; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const qc = useQueryClient();
  const ref = useRef<HTMLDialogElement>(null);
  const [name, setName] = useState(nextName);
  const [goal, setGoal] = useState('');
  const [weeks, setWeeks] = useState(2);
  const [start, setStart] = useState(todayIso());
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  const create = useMutation({
    mutationFn: () =>
      api(`/projects/${projectId}/sprints`, {
        method: 'POST',
        body: JSON.stringify({ name: name.trim() || null, goal: goal.trim() || null, start_date: start, end_date: endDate(start, weeks) }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: sprintKey(projectId) });
      ref.current?.close();
    },
    onError: (e) => toast.error(describeApiError(e, t('Could not add the sprint.'))),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (start) create.mutate();
  };
  return (
    <dialog ref={ref} className="spd" aria-labelledby="spd-t" onClose={onClose}>
      <form onSubmit={submit}>
        <div className="spd-head">
          <h2 id="spd-t">{t('Create sprint')}</h2>
          <button type="button" className="spd-x" aria-label={t('Close')} onClick={() => ref.current?.close()}>×</button>
        </div>
        <p className="spd-hint">{t('Plan a focused week or two. Add tasks after creating the sprint.')}</p>
        <label htmlFor="spd-name">{t('Sprint name')}</label>
        <input id="spd-name" type="text" required value={name} onChange={(e) => setName(e.target.value)} />
        <label htmlFor="spd-goal">{t('Sprint goal (optional)')}</label>
        <input id="spd-goal" type="text" value={goal} onChange={(e) => setGoal(e.target.value)} />
        <fieldset>
          <legend>{t('Duration')}</legend>
          <div className="spd-seg">
            {[1, 2].map((w) => (
              <button key={w} type="button" aria-pressed={weeks === w} onClick={() => setWeeks(w)}>
                {t(w === 1 ? '1 week' : '2 weeks')}
              </button>
            ))}
          </div>
        </fieldset>
        <label htmlFor="spd-start">{t('Start date')}</label>
        <input id="spd-start" type="date" required value={start} onChange={(e) => setStart(e.target.value)} />
        <p className="spd-hint">
          {start ? t('Ends {date} · {n} calendar days', { date: formatDate(endDate(start, weeks)), n: weeks * 7 }) : t('Pick a start date')}
        </p>
        <p className="spd-hint">{t('Saved as Planned. Your active sprint will keep running.')}</p>
        <div className="spd-foot">
          <button type="button" className="btn secondary" onClick={() => ref.current?.close()}>{t('Cancel')}</button>
          <button type="submit" className="btn" disabled={create.isPending || !start}>{t('Create sprint')}</button>
        </div>
      </form>
    </dialog>
  );
}

/** Sprints of a project: the active one, the next planned one and the default name for a new sprint. */
export function useSprints(projectId: string) {
  const sprints = useQuery({ queryKey: sprintKey(projectId), queryFn: () => api<{ items: Sprint[] }>(`/projects/${projectId}/sprints`), retry: false });
  const items = sprints.data?.items ?? [];
  return {
    sprints,
    active: items.find((s) => s.state === 'active'),
    planned: items.find((s) => s.state === 'planned'),
    nextName: `Sprint ${String(items.length + 1).padStart(2, '0')}`,
  };
}

/**
 * Sprint planning inside the Backlog tab (sprint-planning.html): the planned sprint with its tasks and Start sprint, or
 * a prompt to create one. Backlog rows add tasks to the planned sprint.
 */
export function SprintPlanning({ projectId, isPm, active, planned, nextName }: { projectId: string; isPm: boolean; active?: Sprint; planned?: Sprint; nextName: string }) {
  const { t } = usePrefs();
  const toast = useToast();
  const qc = useQueryClient();
  const [creating, setCreating] = useState(false);
  const plannedTasks = useProjectTasks(projectId, emptyFilter, { sprintId: planned?.id, enabled: !!planned });
  const inSprint = planned ? plannedTasks.data?.items ?? [] : [];
  const start = useMutation({
    mutationFn: (s: Sprint) => api(`/projects/${projectId}/sprints/${s.id}/start`, { method: 'POST', body: JSON.stringify({ version: s.version }) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: sprintKey(projectId) });
      void qc.invalidateQueries({ queryKey: ['projects', projectId] });
      void qc.invalidateQueries({ queryKey: ['tasks'] });
    },
    onError: (e) => toast.error(describeApiError(e, t('Could not update the sprint.'))),
  });
  const count = (n: number) => t(n === 1 ? '{n} task' : '{n} tasks', { n });

  if (!planned && !isPm) return null;
  return (
    <>
      {planned ? (
        <section className="sp-card" id="planned" aria-label={planned.name}>
          <div className="sp-card-top">
            <h3>{planned.name} · {t('Planned')}</h3>
            {isPm && <button type="button" className="btn" disabled={!!active || start.isPending} onClick={() => start.mutate(planned)}>{t('Start sprint')}</button>}
          </div>
          <p>{formatDate(planned.start_date)} – {formatDate(planned.end_date)} · {count(inSprint.length)}</p>
          {planned.goal && <p className="sp-goal">{t('Goal: {goal}', { goal: planned.goal })}</p>}
          {active && isPm && <p className="sp-note">{t('Add work below. Finish {name} before starting this sprint.', { name: active.name })}</p>}
          {inSprint.map((k) => (
            <TaskRow key={k.id} task={k} />
          ))}
        </section>
      ) : (
        <section className="sp-card" id="empty">
          <div className="sp-card-top">
            <div>
              <h3>{t('Plan the next sprint')}</h3>
              <p>{t('Create a 1- or 2-week sprint, then add tasks from the backlog.')}</p>
            </div>
            <button type="button" className="btn" onClick={() => setCreating(true)}>{t('Create sprint')}</button>
          </div>
        </section>
      )}
      {creating && <CreateSprint projectId={projectId} nextName={nextName} onClose={() => setCreating(false)} />}
    </>
  );
}

/** Moves one backlog task into the planned sprint. */
export function useAddToSprint(projectId: string, sprintId: string | undefined) {
  const { t } = usePrefs();
  const toast = useToast();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (task: Task) => api(`/projects/${projectId}/sprints/move-tasks`, { method: 'POST', body: JSON.stringify({ task_ids: [task.id], sprint_id: sprintId }) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: sprintKey(projectId) });
      void qc.invalidateQueries({ queryKey: ['tasks'] });
    },
    onError: (e) => toast.error(describeApiError(e, t('Could not add the tasks.'))),
  });
}

/** One task row of the planned sprint: key and title, status and assignee. */
function TaskRow({ task }: { task: Task }) {
  const { t } = usePrefs();
  return (
    <div className="sp-row">
      <Link className="sp-title" to={paths.task(task.id)}>{task.key} · {task.title}</Link>
      <span>{t(task.status.name)}</span>
      <span>{task.assignee?.name ?? t('Unassigned')}</span>
    </div>
  );
}
