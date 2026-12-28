import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { dayMonth, longDate } from '@/features/client/format';
import { nextMilestone, useClientPortal } from '@/features/client/clientPortalApi';
import { HEALTH_LABEL } from '@/features/client/labels';
import { Icon } from '@/features/client/icons';
import { PortalPending } from '@/features/client/ui';
import type { ClientProject } from '@/features/client/types';
import type { TaskStats } from '@/features/projects/taskStatsApi';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import '@/features/client/clientScreens.css';
import '@/shared/ui/cardLink.css';

const isExternal = (p: ClientProject) => Boolean(p.organisation);

/** Account Manager dashboard (design.html): portfolio stats, projects at a glance, tasks needing attention and next actions. */
export function AmHomePage() {
  const { t, lang } = usePrefs();
  const query = useClientPortal();
  const { data } = query;
  if (!data) return <PortalPending query={query} />;

  const { projects, today, organisation } = data;
  // FE-60: blocked = the status *category* (a renamed or extra blocked status counts too), with or without a
  // due date; overdue = open and past due, blocked ones included. Same rules as task-stats and Project Health.
  const tasks = projects.flatMap((p) => (p.workItems ?? []).map((task) => ({ p, task })));
  const blocked = tasks.filter(({ task }) => task.category === 'blocked');
  const overdue = tasks.filter(({ task }) => !task.done && task.dueDate && task.dueDate < today);
  const attention = [...blocked, ...overdue.filter(({ task }) => task.category !== 'blocked')].slice(0, 2);
  // The counts come from the server (no 200-task limit); the lists above only fill the cards' text.
  const total = (pick: (s: TaskStats) => number, fallback: number) =>
    projects.every((p) => p.taskStats) ? projects.reduce((n, p) => n + pick(p.taskStats!), 0) : fallback;
  const blockedCount = total((s) => s.blocked, blocked.length);
  const overdueCount = total((s) => s.overdue, overdue.length);
  const external = projects.filter(isExternal).length;
  // FE-58: "active" is the project's own status, not whether a status report was published.
  const active = projects.filter((p) => p.status === 'active').length;
  const upcoming = projects
    .flatMap((p) => p.milestones.filter((m) => m.state !== 'done' && m.dueDate >= today).map((m) => ({ p, m })))
    .sort((a, b) => a.m.dueDate.localeCompare(b.m.dueDate))
    .slice(0, 2);

  return (
    <div className="cp">
      <section className="cx-welcome">
        <h1>{t('Your account portfolio')}</h1>
      </section>

      <section className="cx-stats" aria-label={t('Summary')}>
        <Link className="cx-card cx-stat card-link" to={paths.amProjects}>
          <div className="cx-l">{t('Total projects')}</div>
          <Icon name="folder" className="cx-ico cx-stat-ico" />
          <div className="cx-n">{projects.length}</div>
          <div className="cx-s">{t('{a} external · {b} internal', { a: external, b: projects.length - external })}</div>
        </Link>
        <Link className="cx-card cx-stat card-link" to={`${paths.amProjects}?status=active`}>
          <div className="cx-l">{t('Active projects')}</div>
          <Icon name="layers" className="cx-ico cx-stat-ico cx-blue" strokeWidth={1.5} />
          <div className="cx-n">{active}</div>
          <div className="cx-s">{t('Projects in progress')}</div>
        </Link>
        <Link className="cx-card cx-stat card-link" to={paths.amBlockedTasks}>
          <div className="cx-l">{t('Blocked tasks')}</div>
          <Icon name="flag" className="cx-ico cx-stat-ico cx-orange" strokeWidth={1.5} />
          <div className="cx-n">{blockedCount}</div>
          <div className="cx-s">{blocked[0] ? blocked[0].task.title : t('Nothing blocked')}</div>
        </Link>
        <Link className="cx-card cx-stat card-link" to={paths.amOverdueTasks}>
          <div className="cx-l">{t('Overdue tasks')}</div>
          <Icon name="clock" className="cx-ico cx-stat-ico cx-red" />
          <div className="cx-n">{overdueCount}</div>
          <div className="cx-s">{t('Open tasks past due · {date}', { date: dayMonth(lang, today) })}</div>
        </Link>
      </section>

      <section className="cx-lower cx-actions">
        <article className="cx-card cx-lcard">
          <div className="cx-hd"><h3>{t('Needs attention')}</h3></div>
          {attention.map(({ p, task }) => (
            <div className="cx-upd panel-link" key={`${p.id}-${task.id}`}>
              <div className="cx-t"><Link className="card-link-cover" to={paths.amProject(p.id)}>{task.title}</Link></div>
              <div className="cx-s">{t(task.category === 'blocked' ? 'Blocked' : 'Overdue')} · {p.name} · {task.dueDate ? t('Due {date}', { date: dayMonth(lang, task.dueDate) }) : t('No due date')}</div>
            </div>
          ))}
          {!attention.length && <div className="cx-s">{t('Nothing needs attention')}</div>}
          <p className="cx-due"><Link to={paths.amProjects}>{t('Review task list')}</Link></p>
        </article>
        <article className="cx-card cx-lcard">
          <div className="cx-hd"><h3>{t('Your next actions')}</h3></div>
          {upcoming.map(({ p, m }) => (
            <div className="cx-upd panel-link" key={`${p.id}-${m.id}`}>
              <div className="cx-t"><Link className="card-link-cover" to={paths.amMilestones(p.id)}>{m.name} · {dayMonth(lang, m.dueDate)}</Link></div>
              <div className="cx-s">{p.name}</div>
            </div>
          ))}
          {!upcoming.length && <div className="cx-s">{t('Nothing to show yet')}</div>}
          <p className="cx-due"><Link to={paths.amProjects}>{t('Open my task')}</Link></p>
        </article>
      </section>

      <div className="cx-sec">
        <h2>{t('Projects at a glance')}</h2>
        <Link to={paths.amProjects}>{t('View all projects')}</Link>
      </div>
      <section className="cx-proj-grid">
        {projects.map((p) => {
          const next = nextMilestone(p, today);
          const completion = p.taskStats?.progress_percent ?? null;
          return (
            <article className="cx-card cx-pcard card-link-area" key={p.id}>
              <div className="cx-hd">
                <span className="cx-picon"><Icon name={isExternal(p) ? 'briefcase' : 'layers'} className="cx-ico cx-22" strokeWidth={1.6} /></span>
                <div>
                  <h3><Link className="card-link-cover" to={paths.amProject(p.id)}>{p.name}</Link></h3>
                  <div className="cx-co">{p.organisation ?? organisation}</div>
                </div>
              </div>
              <div className="cx-tags">
                <span className="cx-tag">{t(isExternal(p) ? 'External' : 'Internal')}</span>
                <span className="cx-tag">{t(p.status ? STATUS_LABEL[p.status] : 'Planned')}</span>
                <span className={`cx-tag cx-${p.health ?? 'none'}`}>{t(HEALTH_LABEL[p.health ?? 'none'])}</span>
              </div>
              <div className="cx-prow"><span>{t('Task completion')}</span><b>{completion ?? '–'}{completion !== null && '%'}</b></div>
              <div className="cx-bar" role="progressbar" aria-valuenow={completion ?? undefined} aria-valuemin={0} aria-valuemax={100}>
                <i style={{ width: `${completion ?? 0}%` }} />
              </div>
              <p className="cx-note">{p.note ? t(p.note) : next ? t('Next milestone: {name}', { name: next.name }) : t('No eligible tasks planned yet')}</p>
              <p className="cx-due">{p.dueDate ? t('Due {date}', { date: longDate(lang, p.dueDate) }) : t('Dates to be planned')}</p>
            </article>
          );
        })}
      </section>

    </div>
  );
}
