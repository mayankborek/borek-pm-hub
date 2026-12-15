import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import { usePortalPaths } from './portalPaths';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { dayMonth, localDay, longDate, paddedDate, pct } from './format';
import { nextOpenMilestone, useClientPortal } from './clientPortalApi';
import { HEALTH_LABEL } from './labels';
import { Icon } from './icons';
import { EmptyCard, PortalPending } from './ui';
import './clientScreens.css';

const WINDOW_DAYS = 14;
const addDays = (iso: string, n: number) => new Date(Date.parse(`${iso}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);

export function ClientHomePage() {
  const pp = usePortalPaths();
  const { user } = useAuth();
  const { t, lang } = usePrefs();
  const query = useClientPortal();
  const { data } = query;
  if (!data) return <PortalPending query={query} />;

  const { projects, today, updates, organisation, kpis, latestReport } = data;
  const firstName = user?.name.split(' ')[0] ?? '';
  // Not reached yet, by date: overdue ones first, so a late milestone never disappears from the dashboard.
  const open = projects
    .flatMap((p) => p.milestones.filter((m) => m.state !== 'done').map((m) => ({ p, m })))
    .sort((a, b) => a.m.dueDate.localeCompare(b.m.dueDate) || a.p.name.localeCompare(b.p.name));
  const soon = open.filter(({ m }) => m.dueDate >= today && m.dueDate <= addDays(today, WINDOW_DAYS));
  const awaiting = projects.reduce((n, p) => n + p.clientActions, 0);
  const waitingProject = projects.find((p) => p.clientActions > 0);

  return (
    <>
      <section className="cx-welcome">
        <h1>{t('Welcome back, {name}', { name: firstName })}</h1>
        <p>{organisation} · {t('Your client workspace')}</p>
      </section>

      <section className="cx-stats" aria-label={t('Summary')}>
        <div className="cx-card cx-stat">
          <div className="cx-l">{t('Active projects')}</div>
          <Icon name="folder" className="cx-ico cx-stat-ico" />
          <div className="cx-n">{kpis?.activeProjects ?? projects.length}</div>
          <div className="cx-s">{t('Currently in delivery')}</div>
        </div>
        <div className="cx-card cx-stat">
          <div className="cx-l">{t('Awaiting your input')}</div>
          <Icon name="layers" className="cx-ico cx-stat-ico cx-blue" strokeWidth={1.5} />
          <div className="cx-n">{awaiting}</div>
          <div className="cx-s">{awaiting === 1 ? t('1 item needs your input') : awaiting ? t('{n} items need your input', { n: awaiting }) : t('No input needed from you')}</div>
          {waitingProject && (
            <Link className="cx-stat-link" to={paths.clientRequirements(waitingProject.id)}>{t('Review now')} <Icon name="arrow" className="cx-ico cx-11" strokeWidth={2} /></Link>
          )}
        </div>
        <div className="cx-card cx-stat">
          <div className="cx-l">{t('Upcoming milestones')}</div>
          <Icon name="ban" className="cx-ico cx-stat-ico cx-orange" strokeWidth={1.5} />
          <div className="cx-n">{soon.length}</div>
          <div className="cx-s">{t('Next {n} days', { n: WINDOW_DAYS })}</div>
        </div>
        <div className="cx-card cx-stat">
          <div className="cx-l">{t('Shared reports')}</div>
          <Icon name="clock" className="cx-ico cx-stat-ico" />
          <div className="cx-n">{kpis?.sharedReports ?? 0}</div>
          <div className="cx-s">{t('Published reports available')}</div>
        </div>
      </section>

      <section className="cx-card cx-latest" aria-labelledby="cx-latest-h">
        <h2 id="cx-latest-h">{t('Latest report')}</h2>
        {latestReport ? (
          <>
            <span className="cx-pub">{t('Published · {date}', { date: paddedDate(lang, localDay(latestReport.publishedAt)) })}</span>
            <div className="cx-t">{latestReport.title}</div>
            <div className="cx-m">{t('{name} · Shared by your Project Manager', { name: latestReport.projectName })}</div>
            <Link className="cx-btn" to={pp.report(latestReport.projectId, latestReport.id)}>
              {t('View report')} <Icon name="arrow" />
            </Link>
          </>
        ) : (
          <div className="cx-m" style={{ marginTop: 20 }}>{t('No reports have been shared yet')}</div>
        )}
      </section>

      <div className="cx-sec">
        <h2>{t('My projects')}</h2>
        <Link to={pp.projects}>{t('View all projects')}</Link>
      </div>
      {!projects.length && <EmptyCard title="No projects yet" text="Your projects appear here as soon as your Project Manager sets them up." />}
      <section className="cx-proj-grid">
        {projects.map((p) => {
          const next = nextOpenMilestone(p);
          const late = !!next && next.dueDate < today;
          return (
            <article className="cx-card cx-pcard" key={p.id}>
              <div className="cx-hd">
                <span className="cx-picon"><Icon name="briefcase" className="cx-ico cx-22" strokeWidth={1.6} /></span>
                <div>
                  <h3><Link to={pp.project(p.id)}>{p.name}</Link></h3>
                  <div className="cx-co">{organisation}</div>
                </div>
              </div>
              <div className="cx-tags">
                <span className="cx-tag">{t(p.status ? STATUS_LABEL[p.status] : 'Active')}</span>
                <span className={`cx-tag cx-${p.health ?? 'none'}`}>{t(HEALTH_LABEL[p.health ?? 'none'])}</span>
              </div>
              <div className="cx-prow"><span>{t('Published progress')}</span><b>{pct(p.progress)}</b></div>
              <div className="cx-bar" role="progressbar" aria-valuenow={p.progress ?? undefined} aria-valuemin={0} aria-valuemax={100}>
                <i style={{ width: `${p.progress ?? 0}%` }} />
              </div>
              <p className={late ? 'cx-note cx-late' : 'cx-note'}>
                {p.note ? t(p.note) : !next ? t('Nothing planned') : late ? t('Overdue milestone: {name}', { name: next.name }) : t('Next milestone: {name}', { name: next.name })}
              </p>
              {p.dueDate && <p className="cx-due">{t('Due {date}', { date: longDate(lang, p.dueDate) })}</p>}
            </article>
          );
        })}
      </section>

      <section className="cx-lower">
        <article className="cx-card cx-lcard">
          <div className="cx-hd">
            <h3>{t('Upcoming milestones')}</h3>
            {projects[0] && (
              <Link to={pp.milestones(projects[0].id)}>
                {t('View all')} <Icon name="arrow" className="cx-ico cx-11" strokeWidth={2} />
              </Link>
            )}
          </div>
          {!open.length && <p className="cx-empty">{t('Nothing planned')}</p>}
          {open.slice(0, 3).map(({ p, m }) => (
            <div className="cx-ms" key={`${p.id}-${m.id}`}>
              <span className="cx-d">{dayMonth(lang, m.dueDate)}</span>
              <div>
                <div className="cx-t">{m.name}</div>
                <div className="cx-s">{m.dueDate < today && <b className="cx-late">{t('Overdue')} · </b>}{p.name}</div>
              </div>
            </div>
          ))}
        </article>
        <article className="cx-card cx-lcard">
          <div className="cx-hd"><h3>{t('Recent updates')}</h3></div>
          {!updates.length && <p className="cx-empty">{t('No updates have been shared yet.')}</p>}
          {updates.slice(0, 3).map((u) => (
            <div className="cx-upd" key={u.id}>
              <div className="cx-t">{t(u.title)}</div>
              <div className="cx-s">{u.meta}</div>
            </div>
          ))}
        </article>
      </section>
    </>
  );
}
