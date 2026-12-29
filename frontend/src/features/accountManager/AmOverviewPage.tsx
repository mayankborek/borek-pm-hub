import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { FilterSelect } from '@/shared/ui/FilterSelect';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ListPager, usePaged } from '@/features/admin/AdminUi';
import { nextMilestone } from '@/features/client/clientPortalApi';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { longDate } from '@/features/client/format';
import type { ClientProject } from '@/features/client/types';
import { Progress } from '@/features/projects/ProjectOverviewPage';
import { useTaskStats, type TaskStats } from '@/features/projects/taskStatsApi';
import { EMPTY_VIEW, inWorkView, WorkTiles, workViews, type WorkView } from '@/features/projects/WorkTiles';
import { Due } from '@/features/tasks/MyWorkPage';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { PRIORITY_LABEL } from './amWork';

const ROWS = 6;

/** Project overview, laid out like the PM's (projects/ProjectOverviewPage): figures, the open tasks, details and progress. */
export function AmOverviewPage() {
  const { project } = useProjectContext();
  // FE-60: counts come from the server (GET task-stats): blocked = the blocked status category, no 200-task limit.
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
    <div className="dov pm-desk">
      <WorkTiles stats={stats} view={view} onView={show} />
      <div className="dov-columns">
        <div className="dov-main">
          <div ref={list}><OpenTasks project={project} stats={stats} view={view} onView={setView} /></div>
          <Details project={project} today={stats.today} teamMembers={stats.team_members} milestones={paths.amMilestones(project.id)} />
        </div>
        <Progress stats={stats} />
      </div>
    </div>
  );
}

/** Read only: Account Managers have no task page, so the rows do not open anything. */
function OpenTasks({ project, stats, view, onView }: { project: ClientProject; stats: TaskStats; view: WorkView; onView: (view: WorkView) => void }) {
  const { t } = usePrefs();
  const tasks = (project.workItems ?? [])
    .filter((task) => !task.done && inWorkView(view, task.category, task.dueDate, stats.today))
    .sort((a, b) => (a.dueDate ?? '9999').localeCompare(b.dueDate ?? '9999'));
  const paged = usePaged(tasks, ROWS);
  const { setPage } = paged;
  useEffect(() => setPage(1), [view, setPage]);

  return (
    <section className="workdesk-list" aria-labelledby="am-project-tasks">
      <div className="workdesk-controls">
        <h3 id="am-project-tasks">{t('Tasks')}</h3>
        <FilterSelect label="Filter tasks" options={workViews(stats)} value={view} onChange={onView} />
      </div>
      {!tasks.length && <p className="pm-desk-note">{t(EMPTY_VIEW[view])}</p>}
      {paged.shown.map((task) => (
        <article className="workdesk-card" key={task.id}>
          <div className="workdesk-task-info">
            <span className="workdesk-task"><strong>{task.title}</strong></span>
            <div className="workdesk-task-meta"><span className="workdesk-key">{task.ref}</span><span>{task.assignee ?? t('Unassigned')}</span></div>
          </div>
          <span className={`workdesk-status is-${task.category}`}><i aria-hidden="true" />{t(task.status)}</span>
          <span className={`workdesk-priority is-${task.priority}`}>{t(PRIORITY_LABEL[task.priority])}</span>
          <Due task={{ due_date: task.dueDate, status: { category: task.category ?? '' } }} />
        </article>
      ))}
      {paged.pages > 1 && <ListPager paged={paged} label="Showing {from}–{to} of {total} tasks" />}
    </section>
  );
}

/** Also on the Manager's project overview; `milestones` is the role's milestones page. */
export function Details({ project, today, teamMembers, milestones }: { project: ClientProject; today: string; teamMembers: number; milestones: string }) {
  const { t, lang } = usePrefs();
  const next = nextMilestone(project, today);
  return (
    <section className="dov-card" aria-labelledby="am-project-details">
      <div className="dov-card-head">
        <h2 id="am-project-details">{t('Project details')}</h2>
        <Link className="dov-link" to={milestones}>{t('View milestones')}</Link>
      </div>
      <dl className="dov-details">
        <div><dt>{t('Next milestone')}</dt><dd>{next ? next.name : t('Not set')}{next && <small>{longDate(lang, next.dueDate)}</small>}</dd></div>
        <div><dt>{t('Target end date')}</dt><dd>{project.dueDate ? longDate(lang, project.dueDate) : t('Not set')}</dd></div>
        {project.organisation && <div><dt>{t('Client')}</dt><dd>{project.organisation}</dd></div>}
        <div><dt>{t('Project Manager')}</dt><dd>{project.projectManager ?? t('Not assigned')}</dd></div>
        <div><dt>{t('Team members')}</dt><dd>{teamMembers}</dd></div>
      </dl>
    </section>
  );
}
