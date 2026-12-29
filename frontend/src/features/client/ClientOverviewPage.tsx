import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { AwaitingInput } from './AwaitingInput';
import { nextMilestone, sharedReports, upcomingMilestones } from './clientPortalApi';
import { useProjectContext } from './ClientProjectLayout';
import { longDate, shortDate } from './format';
import { CR_LABEL } from './labels';
import { useSharedReportsOf } from './reportsApi';
import { SideList } from './SideList';
import type { ClientProject } from './types';
import '@/shared/ui/cardLink.css';
import '@/features/projects/projectOverview.css';
import './clientHome.css';

/** Half a year of weekly bars at most. */
const MAX_WEEKS = 26;
const SIDE_ROWS = 3;
const DAY = 86_400_000;
const daysBetween = (from: string, to: string) => Math.max(0, Math.round((Date.parse(to) - Date.parse(from)) / DAY));

/** Project overview, laid out like the staff's (accountManager/AmOverviewPage), with what is shared with the client. */
export function ClientOverviewPage() {
  const { project, today } = useProjectContext();
  const { t, lang } = usePrefs();
  const generated = useSharedReportsOf([project.id]);

  const approvals = project.changeRequests.filter((c) => c.status === 'waiting_for_client').length;
  const reports = [
    ...sharedReports([project]).map(({ r }) => ({ id: r.id, title: r.title, on: r.publishedAt })),
    ...(generated.byProject[0] ?? []).map((r) => ({ id: r.id, title: r.title, on: r.shared_at ?? '' })),
  ].sort((a, b) => b.on.localeCompare(a.on));
  // The ones waiting for the client's approval are in "Awaiting your input".
  const requests = project.changeRequests.filter((c) => c.status === 'pending' || c.status === 'in_review');
  const tiles = [
    { label: 'Milestones completed', value: `${project.milestones.filter((m) => m.state === 'done').length} / ${project.milestones.length}`, to: paths.clientMilestones(project.id) },
    { label: 'Days left', value: project.dueDate ? daysBetween(today, project.dueDate) : '–' },
    { label: 'Awaiting your input', value: project.clientActions, to: project.clientActions > approvals ? paths.clientAwaitingInput : paths.clientChangeRequests(project.id) },
    { label: 'Shared reports', value: generated.isPending ? '–' : project.reports.length + generated.total, to: paths.clientReports(project.id) },
  ];

  return (
    <div className="dov pm-desk am-desk workdesk ch">
      <dl className="workdesk-summary" aria-label={t('Metrics overview')}>
        {tiles.map((tile) => (
          <div className={tile.to ? 'card-link-area' : undefined} key={tile.label}>
            <dt>{tile.to ? <Link className="card-link-cover" to={tile.to}>{t(tile.label)}</Link> : t(tile.label)}</dt>
            <dd>{tile.value}</dd>
          </div>
        ))}
      </dl>
      <div className="dov-columns">
        <div className="dov-main">
          <AwaitingInput projects={[project]} />
          <ProgressCard project={project} />
          {project.latestUpdate && (
            <section className="dov-card" aria-labelledby="client-update">
              <div className="dov-card-head">
                <h2 id="client-update">{t('Latest project update')}</h2>
                <small className="ch-muted">{longDate(lang, project.latestUpdate.date)}</small>
              </div>
              <p className="ch-update">{project.latestUpdate.text}</p>
              {project.publishedBy && <p className="ch-by">{project.publishedBy.name} · {t(project.publishedBy.role)}</p>}
            </section>
          )}
          <Details project={project} today={today} />
        </div>
        <div className="pm-desk-side">
          <SideList id="client-reports" title="Latest reports" empty="No reports have been shared yet" all={paths.clientReports(project.id)}>
            {reports.slice(0, SIDE_ROWS).map((r) => (
              <li className="panel-link" key={r.id}>
                <Link className="card-link-cover" to={paths.clientReport(project.id, r.id)}>{r.title}</Link>
                {r.on && <span>{longDate(lang, r.on.slice(0, 10))}</span>}
              </li>
            ))}
          </SideList>
          <SideList id="client-milestones" title="Upcoming milestones" empty="Nothing planned" all={paths.clientMilestones(project.id)}>
            {upcomingMilestones([project], today).all.slice(0, SIDE_ROWS).map(({ m }) => (
              <li className="panel-link" key={m.id}>
                <Link className="card-link-cover" to={paths.clientMilestones(project.id)}>{m.name}</Link>
                <span>{t('Due {date}', { date: longDate(lang, m.dueDate) })}</span>
              </li>
            ))}
          </SideList>
          <SideList id="client-requests" title="Open change requests" empty="No open change requests" all={paths.clientChangeRequests(project.id)}>
            {requests.slice(0, SIDE_ROWS).map((c) => (
              <li className="panel-link" key={c.id}>
                <Link className="card-link-cover" to={paths.clientChangeRequest(project.id, c.id)}>{c.title}</Link>
                <span>{c.ref} · {t(CR_LABEL[c.status])}</span>
              </li>
            ))}
          </SideList>
        </div>
      </div>
    </div>
  );
}

/** Overall progress and, once there is any, one bar per week since the start. */
function ProgressCard({ project }: { project: ClientProject }) {
  const { t, lang } = usePrefs();
  const percent = project.progress;
  const weeks = (project.progressTrend ?? []).slice(-MAX_WEEKS);
  return (
    <section className="dov-card" aria-labelledby="client-progress">
      <div className="dov-card-head">
        <h2 id="client-progress">{t('Project progress')}</h2>
        <strong>{percent === null ? '—' : `${percent}%`}</strong>
      </div>
      <div className="dov-bar" role="progressbar" aria-label={t('Project progress')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent ?? undefined}><i style={{ width: `${percent ?? 0}%` }} /></div>
      {percent === null && <p>{t('No progress to show yet')}</p>}
      {weeks.length > 0 && (
        <figure className="ch-chart">
          <div className="ch-axis" aria-hidden="true"><span>100%</span><span>50%</span><span>0%</span></div>
          <div className="ch-weeks" role="img" aria-label={t('Progress per week: {n} percent now', { n: percent ?? 0 })}>
            {weeks.map((w) => (
              <span key={w.weekEnd} title={t('Week ending {date}: {n}%', { date: longDate(lang, w.weekEnd), n: w.percent })}><i style={{ height: `${w.percent}%` }} /></span>
            ))}
          </div>
          <figcaption>
            <span>{shortDate(lang, weeks[0].weekEnd)}</span>
            {weeks.length > 1 && <span>{shortDate(lang, weeks[weeks.length - 1].weekEnd)}</span>}
          </figcaption>
        </figure>
      )}
    </section>
  );
}

function Details({ project, today }: { project: ClientProject; today: string }) {
  const { t, lang } = usePrefs();
  const next = nextMilestone(project, today);
  const target = project.targetDate === undefined ? project.dueDate : project.targetDate;
  return (
    <section className="dov-card" aria-labelledby="client-details">
      <div className="dov-card-head"><h2 id="client-details">{t('Project details')}</h2></div>
      <dl className="dov-details">
        <div><dt>{t('Started')}</dt><dd>{project.startDate ? longDate(lang, project.startDate) : t('Not set')}</dd></div>
        <div><dt>{t('Target completion')}</dt><dd>{target ? longDate(lang, target) : t('Not planned yet')}</dd></div>
        <div><dt>{t('Next milestone')}</dt><dd>{next ? next.name : t('Not set')}{next && <small>{longDate(lang, next.dueDate)}</small>}</dd></div>
        <div><dt>{t('Project Manager')}</dt><dd>{project.projectManager ?? t('Not assigned')}</dd></div>
      </dl>
    </section>
  );
}
