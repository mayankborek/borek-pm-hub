import { useRef, useState } from 'react';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Details } from '@/features/accountManager/AmOverviewPage';
import { PRIORITY_COLOR, PRIORITY_LABEL, statusColor } from '@/features/accountManager/amWork';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import type { ClientProject } from '@/features/client/types';
import { Progress, TeamWork } from '@/features/projects/ProjectOverviewPage';
import { useProject, useUpdateProject } from '@/features/projects/projectsApi';
import { overviewFigures, useTaskStats, type TaskStats } from '@/features/projects/taskStatsApi';
import type { ProjectStatus } from '@/features/projects/types';
import { WorkTiles, type WorkView } from '@/features/projects/WorkTiles';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import '@/shared/ui/filterSelect.css';
import './managerOverview.css';

/** Height of the priority chart's plot, in px. */
const PLOT = 150;

/** Lifecycle steps shown in the status tracker; a cancelled project reaches none of them. */
const STEPS: { status: ProjectStatus; label: string }[] = [
  { status: 'planned', label: 'Planned' },
  { status: 'active', label: 'In progress' },
  { status: 'on_hold', label: 'On hold' },
  { status: 'completed', label: 'Completed' },
];

const KEY_ICON: Record<string, string> = {
  highest: 'm3 7 4-4 4 4M3 12l4-4 4 4',
  high: 'm3 9 4-4 4 4',
  medium: 'M2 5h10M2 9h10',
  low: 'm3 5 4 4 4-4',
  lowest: 'm3 2 4 4 4-4M3 7l4 4 4-4',
};

/** A Manager's project overview, laid out like the PM's (projects/ProjectOverviewPage), with the project status and the two task charts. */
export function ManagerOverviewPage() {
  const { project } = useProjectContext();
  // FE-57: the Manager's portal data carries no tasks, so the counts come from the server (GET task-stats).
  const { data: stats, isError, refetch } = useTaskStats(project.id);
  if (isError) return <ErrorState title="We couldn’t load the task figures" onRetry={() => void refetch()} />;
  if (!stats) return <LoadingState />;
  // Another project starts again on its open tasks.
  return <Overview key={project.id} project={project} stats={stats} />;
}

function Overview({ project, stats }: { project: ClientProject; stats: TaskStats }) {
  const [view, setView] = useState<WorkView>('open');
  const list = useRef<HTMLDivElement>(null);
  // A card shows its tasks in the list below, and brings the list into view on a small screen.
  const show = (next: WorkView) => {
    setView(next);
    list.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  };
  return (
    <div className="dov pm-desk mo">
      <WorkTiles stats={stats} view={view} onView={show} />
      <div className="dov-columns">
        <div className="dov-main">
          <div ref={list}><TeamWork projectId={project.id} stats={stats} view={view} onView={setView} backlog={paths.managerBacklog(project.id)} /></div>
          <div className="mo-charts">
            <StatusChart stats={stats} />
            <PriorityChart stats={stats} />
          </div>
        </div>
        <div className="mo-side">
          <StatusCard projectId={project.id} />
          <Progress stats={stats} counts={false} />
          <Details project={project} today={stats.today} teamMembers={stats.team_members} milestones={paths.managerMilestones(project.id)} />
        </div>
      </div>
    </div>
  );
}

function StatusCard({ projectId }: { projectId: string }) {
  const { t } = usePrefs();
  const { data: detail } = useProject(projectId);
  const update = useUpdateProject(projectId);
  const status = detail?.status;
  const current = STEPS.findIndex((s) => s.status === status);
  return (
    <section className="dov-card" aria-labelledby="mo-status">
      <div className="dov-card-head">
        <h2 id="mo-status">{t('Project status')}</h2>
        <select className="filter-select" value={status ?? ''} aria-label={t('Change status')} disabled={!detail || update.isPending}
          onChange={(e) => detail && update.mutate({ input: { status: e.target.value as ProjectStatus }, version: detail.version })}>
          {!status && <option value="" />}
          {status === 'cancelled' && <option value="cancelled">{t('Cancelled')}</option>}
          {STEPS.map((s) => <option key={s.status} value={s.status}>{t(s.label)}</option>)}
        </select>
      </div>
      <ol className="mo-steps">
        {STEPS.map((s, i) => (
          <li key={s.status} className={i < current ? 'reached' : i === current ? 'reached current' : undefined} aria-current={i === current ? 'step' : undefined}>{t(s.label)}</li>
        ))}
      </ol>
      {update.isError && <p className="mo-error" role="alert">{t('That change could not be saved. Try again.')}</p>}
    </section>
  );
}

function StatusChart({ stats }: { stats: TaskStats }) {
  const { t } = usePrefs();
  // Finished tasks pile up over time and would flatten the other bars, so they start hidden.
  const [showDone, setShowDone] = useState(false);
  const { slices } = overviewFigures(stats);
  const visible = slices.filter((s) => showDone || !s.done);
  const max = Math.max(1, ...visible.map((s) => s.count));
  return (
    <section className="dov-card" aria-labelledby="mo-by-status">
      <div className="dov-card-head">
        <h2 id="mo-by-status">{t('Tasks by status')}</h2>
        <label className="mo-toggle"><input type="checkbox" checked={showDone} onChange={(e) => setShowDone(e.target.checked)} /> {t('Show done')}</label>
      </div>
      <ul className="mo-bars">
        {visible.map((s) => (
          <li key={s.name}>
            <span>{t(s.name)}</span>
            <div><em style={{ width: `${(s.count / max) * 100}%`, background: statusColor(s.name) }} /></div>
            <b>{s.count}</b>
          </li>
        ))}
      </ul>
    </section>
  );
}

function PriorityChart({ stats }: { stats: TaskStats }) {
  const { t } = usePrefs();
  const { byPriority } = overviewFigures(stats);
  // A multiple of 3, so the three lines above zero are whole tasks.
  const axisMax = Math.max(3, Math.ceil(Math.max(0, ...byPriority.map((p) => p.count)) / 3) * 3);
  const ticks = [axisMax, (axisMax * 2) / 3, axisMax / 3, 0];
  return (
    <section className="dov-card" aria-labelledby="mo-by-priority">
      <div className="dov-card-head"><h2 id="mo-by-priority">{t('Tasks by priority')}</h2></div>
      <div className="mo-chart">
        <div className="mo-axis" aria-hidden="true" style={{ height: PLOT }}>
          {ticks.map((tick) => <span key={tick} style={{ bottom: (tick / axisMax) * PLOT }}>{tick}</span>)}
        </div>
        <ul className="mo-columns">
          {byPriority.map((p) => (
            <li key={p.key}>
              <div className="mo-plot" style={{ height: PLOT }}>
                <b>{p.count}</b>
                <em style={{ height: (p.count / axisMax) * PLOT, background: PRIORITY_COLOR[p.key] }} />
              </div>
              <span className="mo-key">
                <svg viewBox="0 0 14 14" stroke={PRIORITY_COLOR[p.key]} aria-hidden="true"><path d={KEY_ICON[p.key]} /></svg>
                {t(PRIORITY_LABEL[p.key])}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
