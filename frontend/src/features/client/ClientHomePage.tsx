import { Link } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { paths } from '@/app/routes';
import { usePortalPaths } from './portalPaths';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { dayMonth, longDate, paddedDate, pct } from './format';
import { UPCOMING_DAYS, nextMilestone, upcomingMilestones, useClientPortal } from './clientPortalApi';
import { useSharedReportsOf } from './reportsApi';
import { HEALTH_LABEL } from './labels';
import { Icon } from './icons';
import { PortalPending } from './ui';
import './clientScreens.css';
import '@/shared/ui/cardLink.css';

export function ClientHomePage() {
  const pp = usePortalPaths();
  const { user } = useAuth();
  const { t, lang } = usePrefs();
  const query = useClientPortal();
  const { data } = query;
  // The Reports tab also lists the generated reports shared with the client, so the card counts both kinds.
  const generated = useSharedReportsOf((data?.projects ?? []).map((p) => p.id));
  if (!data) return <PortalPending query={query} />;

  const { projects, today, updates, organisation } = data;
  const firstName = user?.name.split(' ')[0] ?? '';
  const { all: upcoming, soon } = upcomingMilestones(projects, today);
  const awaiting = projects.reduce((n, p) => n + p.clientActions, 0);
  // What the number is made of: change requests to approve, and per project the requirements to answer.
  const approvals = projects.flatMap((p) => p.changeRequests.filter((c) => c.status === 'waiting_for_client').map((c) => ({ p, c })));
  const answers = projects
    .map((p) => ({ p, n: p.clientActions - approvals.filter((a) => a.p.id === p.id).length }))
    .filter(({ n }) => n > 0);
  // One thing to do opens it, more than one goes to the list below.
  const reports = projects.flatMap((p) => p.reports.map((r) => ({ p, r })));
  const latest = [...reports].sort((a, b) => b.r.publishedAt.localeCompare(a.r.publishedAt))[0];

  return (
    <>
      <section className="cx-welcome">
        <h1>{t('Welcome back, {name}', { name: firstName })}</h1>
        <p>{organisation} · {t('Your client workspace')}</p>
      </section>

      <section className="cx-stats" aria-label={t('Summary')}>
        <Link className="cx-card cx-stat card-link" to={pp.projects}>
          <div className="cx-l">{t('Active projects')}</div>
          <Icon name="folder" className="cx-ico cx-stat-ico" />
          <div className="cx-n">{projects.length}</div>
          <div className="cx-s">{t('Currently in delivery')}</div>
        </Link>
        <Link className="cx-card cx-stat card-link" to={paths.clientAwaitingInput}>
          <div className="cx-l">{t('Awaiting your input')}</div>
          <Icon name="layers" className="cx-ico cx-stat-ico cx-blue" strokeWidth={1.5} />
          <div className="cx-n">{awaiting}</div>
          <div className="cx-s">{awaiting ? t('{n} items need your input', { n: awaiting }) : t('No input needed from you')}</div>
        </Link>
        <Link className="cx-card cx-stat card-link" to={paths.clientAllMilestones}>
          <div className="cx-l">{t('Upcoming milestones')}</div>
          <Icon name="flag" className="cx-ico cx-stat-ico cx-orange" strokeWidth={1.5} />
          <div className="cx-n">{soon.length}</div>
          <div className="cx-s">{t('Next {n} days', { n: UPCOMING_DAYS })}</div>
        </Link>
        <Link className="cx-card cx-stat card-link" to={paths.clientAllReports}>
          <div className="cx-l">{t('Shared reports')}</div>
          <Icon name="clock" className="cx-ico cx-stat-ico" />
          <div className="cx-n">{generated.isPending ? '–' : projects.reduce((n, p) => n + p.reports.length, 0) + generated.total}</div>
          <div className="cx-s">{t('Published reports available')}</div>
        </Link>
      </section>

      {awaiting > 0 && (
        <section className="cx-card cx-lcard cx-awaiting" id="cx-awaiting" aria-labelledby="cx-awaiting-h">
          <div className="cx-hd"><h3 id="cx-awaiting-h">{t('Awaiting your input')}</h3></div>
          {approvals.map(({ p, c }) => (
            <div className="cx-ms" key={c.id}>
              <div>
                <div className="cx-t"><Link to={paths.clientChangeRequest(p.id, c.id)}>{c.ref} · {c.title}</Link></div>
                <div className="cx-s">{t('Your approval is needed')} · {p.name}</div>
              </div>
            </div>
          ))}
          {answers.map(({ p, n }) => (
            <div className="cx-ms" key={p.id}>
              <div>
                <div className="cx-t"><Link to={pp.project(p.id)}>{n === 1 ? t('1 requirement to answer') : t('{n} requirements to answer', { n })}</Link></div>
                <div className="cx-s">{p.name}</div>
              </div>
            </div>
          ))}
        </section>
      )}

      <section className="cx-card cx-latest" aria-labelledby="cx-latest-h">
        <h2 id="cx-latest-h">{t('Latest report')}</h2>
        {latest ? (
          <>
            <span className="cx-pub">{t('Published · {date}', { date: paddedDate(lang, latest.r.publishedAt.slice(0, 10)) })}</span>
            <div className="cx-t">{latest.r.title}</div>
            <div className="cx-m">{t('{name} · Shared by your Project Manager', { name: latest.p.name })}</div>
            <Link className="cx-btn" to={pp.reports(latest.p.id)}>
              {t('View reports')} <Icon name="arrow" />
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
      <section className="cx-proj-grid">
        {projects.map((p) => {
          const next = nextMilestone(p, today);
          return (
            <article className="cx-card cx-pcard card-link-area" key={p.id}>
              <div className="cx-hd">
                <span className="cx-picon"><Icon name="briefcase" className="cx-ico cx-22" strokeWidth={1.6} /></span>
                <div>
                  <h3><Link className="card-link-cover" to={pp.project(p.id)}>{p.name}</Link></h3>
                  <div className="cx-co">{organisation}</div>
                </div>
              </div>
              <div className="cx-tags">
                <span className="cx-tag">{t('Active')}</span>
                <span className={`cx-tag cx-${p.health ?? 'none'}`}>{t(HEALTH_LABEL[p.health ?? 'none'])}</span>
              </div>
              <div className="cx-prow"><span>{t('Progress')}</span><b>{pct(p.progress)}</b></div>
              <div className="cx-bar" role="progressbar" aria-valuenow={p.progress ?? undefined} aria-valuemin={0} aria-valuemax={100}>
                <i style={{ width: `${p.progress ?? 0}%` }} />
              </div>
              <p className="cx-note">{p.note ? t(p.note) : next ? t('Next milestone: {name}', { name: next.name }) : t('Nothing planned')}</p>
              <p className="cx-due">{t('Due {date}', { date: longDate(lang, p.dueDate) })}</p>
            </article>
          );
        })}
      </section>

      <section className="cx-lower">
        <article className="cx-card cx-lcard">
          <div className="cx-hd">
            <h3>{t('Upcoming milestones')}</h3>
            <Link to={`${paths.clientAllMilestones}?show=all`}>
              {t('View all')} <Icon name="arrow" className="cx-ico cx-11" strokeWidth={2} />
            </Link>
          </div>
          {upcoming.slice(0, 3).map(({ p, m }) => (
            <div className="cx-ms panel-link" key={`${p.id}-${m.id}`}>
              <span className="cx-d">{dayMonth(lang, m.dueDate)}</span>
              <div><div className="cx-t"><Link className="card-link-cover" to={pp.milestones(p.id)}>{m.name}</Link></div><div className="cx-s">{p.name}</div></div>
            </div>
          ))}
          {!upcoming.length && <div className="cx-s">{t('Nothing to show yet')}</div>}
        </article>
        <article className="cx-card cx-lcard">
          <div className="cx-hd"><h3>{t('Recent updates')}</h3></div>
          {updates.slice(0, 3).map((u) => (
            <div className="cx-upd panel-link" key={u.id}>
              <div className="cx-t">{u.to ? <Link className="card-link-cover" to={u.to}>{t(u.title)}</Link> : t(u.title)}</div>
              <div className="cx-s">{u.meta}</div>
            </div>
          ))}
          {!updates.length && <div className="cx-s">{t('Nothing to show yet')}</div>}
        </article>
      </section>
    </>
  );
}
