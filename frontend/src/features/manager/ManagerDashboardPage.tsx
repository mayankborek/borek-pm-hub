import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { dayMonth, longDate } from '@/features/client/format';
import { HEALTH_LABEL } from '@/features/client/labels';
import { Icon } from '@/features/client/icons';
import { PortalPending } from '@/features/client/ui';
import { eventHeadline, RAG_HEALTH, useManagerDashboard } from './managerDashboardApi';
import '@/features/client/clientScreens.css';

const WINDOW_DAYS = 14;

/** Manager dashboard (manager.png): four summary cards, My projects, upcoming milestones and recent updates. Everything the Manager oversees, internal projects included. */
export function ManagerDashboardPage() {
  const { user } = useAuth();
  const { t, lang } = usePrefs();
  const query = useManagerDashboard();
  const { data } = query;
  if (!data) return <PortalPending query={query} />;

  const { projects, kpis, upcoming_milestones: upcoming, updates } = data;
  const firstName = user?.name.split(' ')[0] ?? '';

  return (
    <div className="cp">
      <section className="cx-welcome">
        <h1>{t('Welcome back, {name}', { name: firstName })}</h1>
        <p>{t('Your project portfolio')}</p>
      </section>

      <section className="cx-stats" aria-label={t('Summary')}>
        <div className="cx-card cx-stat">
          <div className="cx-l">{t('Active projects')}</div>
          <Icon name="folder" className="cx-ico cx-stat-ico" />
          <div className="cx-n">{kpis.active_projects}</div>
          <div className="cx-s">{t('Currently in delivery')}</div>
        </div>
        <div className="cx-card cx-stat">
          <div className="cx-l">{t('Shared reports')}</div>
          <Icon name="layers" className="cx-ico cx-stat-ico cx-blue" strokeWidth={1.5} />
          <div className="cx-n">{kpis.shared_reports}</div>
          <div className="cx-s">{t('Shared project updates')}</div>
        </div>
        <div className="cx-card cx-stat">
          <div className="cx-l">{t('Upcoming milestones')}</div>
          <Icon name="flag" className="cx-ico cx-stat-ico cx-orange" strokeWidth={1.5} />
          <div className="cx-n">{kpis.upcoming_milestones}</div>
          <div className="cx-s">{t('Next {n} days', { n: WINDOW_DAYS })}</div>
        </div>
        <div className="cx-card cx-stat">
          <div className="cx-l">{t('Requests in review')}</div>
          <Icon name="clock" className="cx-ico cx-stat-ico cx-red" />
          <div className="cx-n">{kpis.requests_in_review}</div>
          <div className="cx-s">{t('Across your projects')}</div>
        </div>
      </section>

      <section className="cx-lower cx-actions">
        <article className="cx-card cx-lcard">
          <div className="cx-hd"><h3>{t('Upcoming milestones')}</h3></div>
          {upcoming.slice(0, 3).map((m) => (
            <div className="cx-ms" key={m.id}>
              <span className="cx-d">{dayMonth(lang, m.due_date)}</span>
              <div><div className="cx-t">{m.name}</div><div className="cx-s"><Link to={paths.managerProject(m.project.id)}>{m.project.name}</Link></div></div>
            </div>
          ))}
          {!upcoming.length && <div className="cx-s">{t('Nothing to show yet')}</div>}
        </article>
        <article className="cx-card cx-lcard">
          <div className="cx-hd"><h3>{t('Recent updates')}</h3></div>
          {updates.slice(0, 3).map((u) => (
            <div className="cx-upd" key={`${u.kind}-${u.entity_id}-${u.occurred_at}`}>
              <div className="cx-t">{t(eventHeadline(u))}</div>
              <div className="cx-s"><Link to={paths.managerProject(u.project.id)}>{u.project.name}</Link> · {u.title}</div>
            </div>
          ))}
          {!updates.length && <div className="cx-s">{t('Nothing to show yet')}</div>}
        </article>
      </section>

      <div className="cx-sec">
        <h2>{t('My projects')}</h2>
        <Link to={paths.managerProjects}>{t('View all projects')}</Link>
      </div>
      <section className="cx-proj-grid">
        {projects.map((p) => {
          const health = p.rag ? RAG_HEALTH[p.rag] : 'none';
          const overall = p.overall_progress;
          const published = p.progress?.percent ?? null;
          return (
            <article className="cx-card cx-pcard" key={p.id}>
              <div className="cx-hd">
                <span className="cx-picon"><Icon name="briefcase" className="cx-ico cx-22" strokeWidth={1.6} /></span>
                <div>
                  <h3><Link to={paths.managerProject(p.id)}>{p.name}</Link></h3>
                  <div className="cx-co">{p.client_organisation?.name ?? t('Internal')}</div>
                </div>
              </div>
              <div className="cx-tags">
                <span className="cx-tag">{t(p.status === 'planned' ? 'Planned' : p.status === 'on_hold' ? 'On hold' : 'Active')}</span>
                <span className={`cx-tag cx-${p.rag ? health : 'none'}`}>{t(HEALTH_LABEL[health])}</span>
              </div>
              <div className="cx-prow"><span>{t('Overall progress')}</span><b>{overall ?? '–'}{overall !== null && '%'}</b></div>
              <div className="cx-bar" role="progressbar" aria-valuenow={overall ?? undefined} aria-valuemin={0} aria-valuemax={100}>
                <i style={{ width: `${overall ?? 0}%` }} />
              </div>
              <div className="cx-prow"><span>{t('Published progress')}</span><b>{published ?? '–'}{published !== null && '%'}</b></div>
              <p className="cx-note">{p.next_milestone ? t('Next milestone: {name}', { name: p.next_milestone.name }) : t('Nothing planned')}</p>
              <p className="cx-due">{t('Due {date}', { date: longDate(lang, p.target_end_date) })}</p>
            </article>
          );
        })}
      </section>

    </div>
  );
}
