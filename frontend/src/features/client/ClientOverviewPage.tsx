import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePortalPaths } from './portalPaths';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { dayMonth, initialsOf, longDate, paddedDate, pct } from './format';
import { nextMilestone } from './clientPortalApi';
import { MILESTONE_BADGE } from './labels';
import { useProjectContext } from './ClientProjectLayout';
import { Icon } from './icons';
import './clientScreens.css';

const SEGMENTS = 25;
const MAX_WEEKS = 26;
const DAY = 86_400_000;
const daysBetween = (from: string, to: string) => Math.max(0, Math.round((Date.parse(to) - Date.parse(from)) / DAY));

export function ClientOverviewPage() {
  const pp = usePortalPaths();
  const { project, today } = useProjectContext();
  const { t, lang } = usePrefs();

  const next = nextMilestone(project, today);
  const done = project.milestones.filter((m) => m.state === 'done').length;
  const filled = Math.round(((project.progress ?? 0) / 100) * SEGMENTS);
  const trend = (project.progressTrend ?? []).slice(-MAX_WEEKS);
  const target = project.targetDate === undefined ? project.dueDate : project.targetDate;
  const approvals = project.changeRequests.filter((c) => c.status === 'waiting_for_client');
  const recent = approvals[0] ?? project.changeRequests.find((c) => c.status === 'in_review');
  const manager = project.publishedBy;
  const nextDate = next && dayMonth(lang, next.dueDate).split(' ');

  return (
    <div className="cx-ov">
      <div className="cx-col">
        <section className="cx-card cx-pp">
          <div className="cx-hd2">
            <span className="cx-lh"><Icon name="chart" /> {t('Project progress')}</span>
          </div>
          <div className="cx-big">
            <strong>{pct(project.progress)}</strong>
            <div>
              <div className="cx-t">{project.progress === null ? t('No progress to show yet') : t('Overall project progress')}</div>
            </div>
          </div>
          {trend.length > 0 ? (
            <>
              <div
                className="cx-segs cx-weeks"
                style={{ gridTemplateColumns: `repeat(${trend.length}, 1fr)` }}
                role="img"
                aria-label={t('Progress per week: {n} percent now', { n: project.progress ?? 0 })}
              >
                {trend.map((p) => (
                  <i key={p.weekEnd} title={t('Week ending {date}: {n}%', { date: longDate(lang, p.weekEnd), n: p.percent })}>
                    <b style={{ height: `${p.percent}%` }} />
                  </i>
                ))}
              </div>
              <p className="cx-trend">{t('One bar per week since the project started.')}</p>
            </>
          ) : (
            <>
              <div className="cx-segs" role="img" aria-label={t('{n} percent progress', { n: project.progress ?? 0 })}>
                {Array.from({ length: SEGMENTS }, (_, i) => <i key={i} className={i < filled ? 'cx-f' : undefined} />)}
              </div>
              <p className="cx-trend">{t('The weekly trend appears once there is progress to measure.')}</p>
            </>
          )}
          <hr />
          <div className="cx-dates">
            <div><div className="cx-k">{t('Started')}</div><div className="cx-v">{longDate(lang, project.startDate)}</div></div>
            <div><div className="cx-k">{t('Target completion')}</div><div className="cx-v">{target ? longDate(lang, target) : t('Not planned yet')}</div></div>
          </div>
        </section>

        <section className="cx-card cx-lu">
          <div className="cx-hd2">
            <span className="cx-lh"><Icon name="file" /> {t('Latest project update')}</span>
            {project.latestUpdate && <span className="cx-dt">{paddedDate(lang, project.latestUpdate.date)}</span>}
          </div>
          <p>{project.latestUpdate ? project.latestUpdate.text : t('No updates have been shared yet.')}</p>
          <hr />
          <div className="cx-by">
            {manager ? (
              <div className="cx-who">
                <span className="cx-avatar" aria-hidden="true">{initialsOf(manager.name)}</span>
                <div><b>{manager.name}</b><span className="cx-r">{t(manager.role)}</span></div>
              </div>
            ) : <span />}
            <Link to={pp.reports(project.id)}>
              {t('View reports')} <Icon name="arrow" className="cx-ico cx-11" />
            </Link>
          </div>
        </section>
      </div>

      <div className="cx-col cx-right">
        <div className="cx-kpis">
          <div className="cx-card cx-kpi">
            <Icon name="flag" />
            <div className="cx-n">{done} / {project.milestones.length}</div>
            <div className="cx-l">{t('Milestones')}</div>
            <div className="cx-s">{t('Completed')}</div>
          </div>
          <div className="cx-card cx-kpi">
            <Icon name="calendar" />
            <div className="cx-n">{project.dueDate ? daysBetween(today, project.dueDate) : '–'}</div>
            <div className="cx-l">{t('Days left')}</div>
            <div className="cx-s">{t('Until {date}', { date: dayMonth(lang, project.dueDate) })}</div>
          </div>
          <div className="cx-card cx-kpi">
            <Icon name="check" />
            <div className="cx-n">{project.clientActions}</div>
            <div className="cx-l">{t('Client actions')}</div>
            <div className="cx-s">
              {approvals.length ? (
                <Link to={approvals.length === 1 ? paths.clientChangeRequest(project.id, approvals[0].id) : pp.changeRequests(project.id)}>{t('Waiting on you')}</Link>
              ) : (
                t(project.clientActions ? 'Waiting on you' : 'Nothing pending')
              )}
            </div>
          </div>
        </div>

        <section className="cx-card cx-nm">
          <h3>{t('Next milestone')}</h3>
          {next && nextDate ? (
            <div className="cx-row">
              <div className="cx-box"><b>{nextDate[0]}</b><small>{(nextDate[1] ?? '').toUpperCase()}</small></div>
              <div>
                <div className="cx-t">{next.name}</div>
                <div className="cx-s">
                  {next.state === 'planned' ? t('Not started') : t(MILESTONE_BADGE[next.state].label)} · {longDate(lang, next.dueDate)}
                </div>
              </div>
            </div>
          ) : (
            <p className="cx-s" style={{ marginTop: 17 }}>{t('Nothing planned')}</p>
          )}
          <Link className="cx-more" to={pp.milestones(project.id)}>
            {t('View milestones')} <Icon name="arrow" className="cx-ico cx-11" strokeWidth={2} />
          </Link>
        </section>

        <section className="cx-card cx-ra">
          <div className="cx-hd2">
            <span className="cx-lh"><Icon name="activity" /> {t('Recent activity')}</span>
          </div>
          <div className="cx-box">
            {recent ? (
              <>
                <div className="cx-t">{t(approvals.length ? 'Your approval is needed' : 'Change request in review')}</div>
                <div className="cx-s">{recent.ref} · {recent.title}</div>
                <Link to={paths.clientChangeRequest(project.id, recent.id)}>
                  {t('View request')} <Icon name="arrow" className="cx-ico cx-11" strokeWidth={2} />
                </Link>
              </>
            ) : (
              <div className="cx-s">{t('No recent activity.')}</div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
