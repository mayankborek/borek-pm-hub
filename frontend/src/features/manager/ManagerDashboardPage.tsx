import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { HealthChip } from '@/features/accountManager/AmProjectParts';
import { longDate, shortDate } from '@/features/client/format';
import { Icon } from '@/features/client/icons';
import { PortalPending } from '@/features/client/ui';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import { eventHeadline, RAG_HEALTH, useManagerDashboard, type DeliveryEvent, type PortfolioProject } from './managerDashboardApi';
import '@/shared/ui/cardLink.css';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/accountManager/amDesk.css';

const PROJECT_ROWS = 8;
const SIDE_ROWS = 4;

/** The page a delivery update is about. Managers have no requirement page: those open the project. */
const eventPath = (e: DeliveryEvent) =>
  e.kind === 'report'
    ? paths.managerStatusReport(e.project.id, e.entity_id)
    : e.kind === 'change_request'
      ? paths.managerChangeRequest(e.project.id, e.entity_id)
      : e.kind === 'milestone'
        ? paths.managerMilestones(e.project.id)
        : paths.managerProject(e.project.id);

/** Projects in trouble first: off track, at risk, then the ones with overdue tasks; the soonest end date first within each. */
const urgency = (p: PortfolioProject) => (p.rag === 'red' ? 0 : p.rag === 'amber' ? 1 : p.tasks.overdue ? 2 : 3);
const byUrgency = (a: PortfolioProject, b: PortfolioProject) =>
  urgency(a) - urgency(b) || (a.target_end_date ?? '9999').localeCompare(b.target_end_date ?? '9999');

/** Manager dashboard: everything the Manager oversees, internal projects included. Same look as the Account Manager's (AmHomePage). */
export function ManagerDashboardPage() {
  const { t, lang } = usePrefs();
  const query = useManagerDashboard();
  const { data } = query;
  if (!data) return <PortalPending query={query} />;

  const { projects, kpis, upcoming_milestones: upcoming, updates } = data;
  const tiles = [
    { label: 'Active projects', value: kpis.active_projects, to: `${paths.managerProjects}?status=active` },
    { label: 'Requests in review', value: kpis.requests_in_review, to: `${paths.managerAllChangeRequests}?status=in_review` },
    { label: 'Upcoming milestones', value: kpis.upcoming_milestones, to: paths.managerUpcomingMilestones },
    { label: 'Shared reports', value: kpis.shared_reports, to: paths.managerSharedReports },
  ];

  return (
    <section className="workdesk pm-desk am-desk" aria-labelledby="manager-desk-title">
      <header className="workdesk-heading">
        <h2 id="manager-desk-title">{t('Your project portfolio')}</h2>
      </header>
      <dl className="workdesk-summary" aria-label={t('Metrics overview')}>
        {tiles.map((tile) => (
          <div className="card-link-area" key={tile.label}>
            <dt><Link className="card-link-cover" to={tile.to}>{t(tile.label)}</Link></dt>
            <dd>{tile.value}</dd>
          </div>
        ))}
      </dl>
      <div className="pm-desk-columns">
        <section className="workdesk-list pm-desk-projects" aria-labelledby="manager-desk-projects">
          <div className="workdesk-controls">
            <h3 id="manager-desk-projects">{t('Projects at a glance')}</h3>
            <Link className="pm-desk-link" to={paths.managerProjects}>{t('View all projects')}</Link>
          </div>
          {[...projects].sort(byUrgency).slice(0, PROJECT_ROWS).map((p) => <ProjectRow key={p.id} p={p} />)}
          {!projects.length && <p className="pm-desk-note">{t('No projects yet')}</p>}
        </section>
        <div className="pm-desk-side">
          <SideList id="manager-desk-milestones" title="Upcoming milestones" empty="Nothing planned">
            {upcoming.slice(0, SIDE_ROWS).map((m) => (
              <li className="panel-link" key={m.id}>
                <Link className="card-link-cover" to={paths.managerMilestones(m.project.id)}>{m.name}</Link>
                <span>{m.project.name} · {t('Due {date}', { date: longDate(lang, m.due_date) })}</span>
              </li>
            ))}
          </SideList>
          <SideList id="manager-desk-updates" title="Recent updates" empty="Nothing to show yet">
            {updates.slice(0, SIDE_ROWS).map((u) => (
              <li className="panel-link" key={`${u.kind}-${u.entity_id}-${u.occurred_at}`}>
                <Link className="card-link-cover" to={eventPath(u)}>{t(eventHeadline(u))}</Link>
                <span>{u.project.name} · {u.title} · {shortDate(lang, u.occurred_at.slice(0, 10))}</span>
              </li>
            ))}
          </SideList>
        </div>
      </div>
    </section>
  );
}

function SideList({ id, title, empty, children }: { id: string; title: string; empty: string; children: ReactNode[] }) {
  const { t } = usePrefs();
  return (
    <section className="workdesk-list pm-desk-next" aria-labelledby={id}>
      <h3 id={id}>{t(title)}</h3>
      <ul>{children.length ? children : <li><span>{t(empty)}</span></li>}</ul>
    </section>
  );
}

function ProjectRow({ p }: { p: PortfolioProject }) {
  const { t, lang } = usePrefs();
  const percent = p.overall_progress;
  const status = p.status === 'active' ? 'Active' : STATUS_LABEL[p.status];
  return (
    <article className="workdesk-card pm-desk-row">
      <div className="workdesk-task-info">
        <Link className="workdesk-task" to={paths.managerProject(p.id)}><strong>{p.name}</strong></Link>
        <div className="workdesk-task-meta">
          <span>
            {[p.client_organisation?.name ?? t('Internal'), t(status), p.next_milestone && t('Next milestone: {name}', { name: p.next_milestone.name })].filter(Boolean).join(' · ')}
            {p.tasks.overdue > 0 && <> · <b className="pm-desk-late">{t('{n} overdue', { n: p.tasks.overdue })}</b></>}
          </span>
        </div>
      </div>
      <HealthChip health={p.rag ? RAG_HEALTH[p.rag] : null} />
      <span className="pm-desk-progress" title={t('Overall progress')}>
        <span role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent ?? undefined} aria-label={t('{name} completion', { name: p.name })}><i style={{ width: `${percent ?? 0}%` }} /></span>
        {percent === null ? '—' : `${percent}%`}
      </span>
      <span className="workdesk-muted">{p.target_end_date ? t('Due {date}', { date: longDate(lang, p.target_end_date) }) : t('Dates to be planned')}</span>
      <span className="workdesk-open" aria-hidden="true"><Icon name="arrow" /></span>
    </article>
  );
}
