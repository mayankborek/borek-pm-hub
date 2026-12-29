import { Link } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { paths } from '@/app/routes';
import { HealthChip } from '@/features/accountManager/AmProjectParts';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { AwaitingInput } from './AwaitingInput';
import { longDate } from './format';
import { nextMilestone, sharedReports, upcomingMilestones, useClientPortal } from './clientPortalApi';
import { useSharedReportsOf } from './reportsApi';
import { Icon } from './icons';
import { SideList } from './SideList';
import type { ClientProject } from './types';
import { PortalPending } from './ui';
import '@/shared/ui/cardLink.css';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/accountManager/amDesk.css';
import './clientHome.css';

const SIDE_ROWS = 4;

/** Client dashboard: what needs an answer first, then the projects. Same look as the Manager's (ManagerDashboardPage). */
export function ClientHomePage() {
  const { user } = useAuth();
  const { t, lang } = usePrefs();
  const query = useClientPortal();
  const { data } = query;
  // The Reports tab also lists the generated reports shared with the client, so the card counts both kinds.
  const generated = useSharedReportsOf((data?.projects ?? []).map((p) => p.id));
  if (!data) return <PortalPending query={query} />;

  const { projects, today, updates, organisation } = data;
  const { all: upcoming, soon } = upcomingMilestones(projects, today);
  const reports = [
    ...sharedReports(projects).map(({ p, r }) => ({ id: r.id, title: r.title, p, on: r.publishedAt })),
    ...projects.flatMap((p, i) => (generated.byProject[i] ?? []).map((r) => ({ id: r.id, title: r.title, p, on: r.shared_at ?? '' }))),
  ].sort((a, b) => b.on.localeCompare(a.on));
  const tiles = [
    // Finished ones are left out, as on the Projects page the card opens.
    { label: 'Active projects', value: projects.filter((p) => (p.progress ?? 0) < 100).length, to: `${paths.clientProjects}?status=active` },
    { label: 'Awaiting your input', value: projects.reduce((n, p) => n + p.clientActions, 0), to: paths.clientAwaitingInput },
    { label: 'Upcoming milestones', value: soon.length, to: paths.clientAllMilestones },
    { label: 'Shared reports', value: generated.isPending ? '–' : projects.reduce((n, p) => n + p.reports.length, 0) + generated.total, to: paths.clientAllReports },
  ];

  return (
    <section className="workdesk pm-desk am-desk ch" aria-labelledby="client-desk-title">
      <header className="workdesk-heading">
        <h2 id="client-desk-title">{t('Welcome back, {name}', { name: user?.name.split(' ')[0] ?? '' })}</h2>
        {organisation && <span className="ch-org">{organisation}</span>}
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
        <div className="ch-main">
          <AwaitingInput projects={projects} showProject />
          <section className="workdesk-list pm-desk-projects" aria-labelledby="client-desk-projects">
            <div className="workdesk-controls">
              <h3 id="client-desk-projects">{t('My projects')}</h3>
              <Link className="pm-desk-link" to={paths.clientProjects}>{t('View all projects')}</Link>
            </div>
            {projects.map((p) => <ProjectRow key={p.id} p={p} today={today} />)}
            {!projects.length && <p className="pm-desk-note">{t('No projects yet')}</p>}
          </section>
        </div>
        <div className="pm-desk-side">
          <SideList id="client-desk-reports" title="Latest reports" empty="No reports have been shared yet" all={paths.clientAllReports}>
            {reports.slice(0, SIDE_ROWS - 1).map((r) => (
              <li className="panel-link" key={r.id}>
                <Link className="card-link-cover" to={paths.clientReport(r.p.id, r.id)}>{r.title}</Link>
                <span>{[r.p.name, r.on && longDate(lang, r.on.slice(0, 10))].filter(Boolean).join(' · ')}</span>
              </li>
            ))}
          </SideList>
          <SideList id="client-desk-milestones" title="Upcoming milestones" empty="Nothing planned" all={`${paths.clientAllMilestones}?show=all`}>
            {upcoming.slice(0, SIDE_ROWS).map(({ p, m }) => (
              <li className="panel-link" key={`${p.id}-${m.id}`}>
                <Link className="card-link-cover" to={paths.clientMilestones(p.id)}>{m.name}</Link>
                <span>{p.name} · {t('Due {date}', { date: longDate(lang, m.dueDate) })}</span>
              </li>
            ))}
          </SideList>
          <SideList id="client-desk-updates" title="Recent updates" empty="Nothing to show yet">
            {updates.slice(0, SIDE_ROWS).map((u) => (
              <li className="panel-link" key={u.id}>
                {u.to ? <Link className="card-link-cover" to={u.to}>{t(u.title)}</Link> : t(u.title)}
                <span>{u.meta}</span>
              </li>
            ))}
          </SideList>
        </div>
      </div>
    </section>
  );
}

function ProjectRow({ p, today }: { p: ClientProject; today: string }) {
  const { t, lang } = usePrefs();
  const next = nextMilestone(p, today);
  return (
    <article className="workdesk-card pm-desk-row">
      <div className="workdesk-task-info">
        <Link className="workdesk-task" to={paths.clientProject(p.id)}><strong>{p.name}</strong></Link>
        <div className="workdesk-task-meta"><span>{next ? t('Next milestone: {name}', { name: next.name }) : t('No upcoming milestones')}</span></div>
      </div>
      <HealthChip health={p.health} />
      <span className="pm-desk-progress" title={t('Overall progress')}>
        <span role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={p.progress ?? undefined} aria-label={t('{name} completion', { name: p.name })}><i style={{ width: `${p.progress ?? 0}%` }} /></span>
        {p.progress === null ? '—' : `${p.progress}%`}
      </span>
      <span className="workdesk-muted">{p.dueDate ? t('Due {date}', { date: longDate(lang, p.dueDate) }) : t('Dates to be planned')}</span>
      <span className="workdesk-open" aria-hidden="true"><Icon name="arrow" /></span>
    </article>
  );
}
