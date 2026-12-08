import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { nextMilestone } from '@/features/client/clientPortalApi';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { PRIORITIES, PRIORITY_COLOR, PRIORITY_ICON, PRIORITY_LABEL, statusColor, statusNames } from './amWork';
import { dateText } from './amUi';
import '@/features/projects/projects.css';

const BAR_AREA = 184;
const WEEK = 7 * 86_400_000;

/** Project overview, laid out like the PM Overview: metrics, next milestone and blockers, tasks by status and priority. */
export function AmOverviewPage() {
  const { project, today } = useProjectContext();
  const { t, lang } = usePrefs();
  const [showDone, setShowDone] = useState(false);
  const next = nextMilestone(project, today);

  const stats = useMemo(() => {
    const work = project.workItems ?? [];
    const done = work.filter((w) => w.done).length;
    const open = work.filter((w) => !w.done);
    const weekEnd = new Date(Date.parse(today) + WEEK).toISOString().slice(0, 10);
    const slices = statusNames(work).map((name) => ({ name, count: work.filter((w) => w.status === name).length }));
    const byPriority = PRIORITIES.map((p) => ({ key: p, count: work.filter((w) => w.priority === p).length }));
    return {
      total: work.length,
      done,
      open: open.length,
      percent: work.length ? Math.round((done / work.length) * 100) : 0,
      due: open.filter((w) => w.dueDate && w.dueDate >= today && w.dueDate < weekEnd).length,
      blocked: open.filter((w) => w.status === 'Blocked').length,
      slices,
      byPriority,
      maxPriority: Math.max(5, ...byPriority.map((p) => p.count)),
    };
  }, [project, today]);

  const metrics = [
    { label: t('Open tasks'), value: stats.open, note: t('{n} due this week', { n: stats.due }) },
    { label: t('Progress'), value: `${stats.percent}%`, note: t('{done} of {total} tasks complete', { done: stats.done, total: stats.total }) },
    { label: t('Completed'), value: stats.done, note: t('Completed tasks') },
    { label: t('Team members'), value: project.teamSize ?? '—', note: t('Assigned to this project') },
  ];
  const axisMax = Math.ceil(stats.maxPriority / 5) * 5;
  const ticks = [axisMax, (axisMax * 2) / 3, axisMax / 3, 0].map(Math.round);
  const visible = stats.slices.filter((s) => showDone || s.name !== 'Done');
  const activeTotal = stats.slices.filter((s) => s.name !== 'Done').reduce((n, s) => n + s.count, 0);
  const barMax = Math.max(1, ...visible.map((s) => s.count));

  return (
    <div className="ov" style={{ marginTop: 20 }}>
      <div className="ov-metrics">
        {metrics.map((m, i) => (
          <section className="ov-metric" key={m.label} aria-label={m.label}>
            <span className={i === 2 ? 'ov-metric-label good' : 'ov-metric-label'}>{m.label}</span>
            <strong>{m.value}</strong>
            <span className="ov-metric-note">{m.note}</span>
          </section>
        ))}
      </div>

      <div className="ov-alerts">
        <section className="ov-alert" aria-label={t('Next milestone')}>
          <div>
            <b>{t('Next milestone')}</b>
            <span>{next ? `${next.name} · ${dateText(lang, next.dueDate)}` : t('Not set')}</span>
          </div>
          <Link to={paths.amMilestones(project.id)}>{t('View milestones')}</Link>
        </section>
        <section className="ov-alert" aria-label={t('Blockers')}>
          <div>
            {stats.blocked > 0 ? (
              <>
                <b className="red">{t(stats.blocked === 1 ? '{n} blocker needs attention' : '{n} blockers need attention', { n: stats.blocked })}</b>
                <span>{t('Review linked work before confirming delivery.')}</span>
              </>
            ) : (
              <>
                <b>{t('No blockers')}</b>
                <span>{t('Nothing is blocked right now.')}</span>
              </>
            )}
          </div>
          {stats.blocked > 0 && <Link to={paths.amBoard(project.id)}>{t('Review blocker')}</Link>}
        </section>
      </div>

      <div className="ov-charts">
        <section className="ov-card" aria-label={t('Tasks by status')}>
          <h3>{t('Tasks by status')}</h3>
          <div className="ov-sub">
            <span>{t('{active} active tasks · {done} done', { active: activeTotal, done: stats.done })}</span>
            <label className="ov-check">
              <input type="checkbox" checked={showDone} onChange={(e) => setShowDone(e.target.checked)} />
              {t('Done')}
            </label>
          </div>
          <div className="sbars" role="img" aria-label={t('{n} tasks by status', { n: stats.total })}>
            {visible.map((s) => (
              <div className="sbar" key={s.name}>
                <span>{t(s.name)}</span>
                <div className="sbar-track">
                  <i style={{ width: `${(s.count / barMax) * 100}%`, background: statusColor(s.name) }} />
                </div>
                <b>{s.count}</b>
              </div>
            ))}
          </div>
        </section>

        <section className="ov-card" aria-label={t('Tasks by priority')}>
          <h3>{t('Tasks by priority')}</h3>
          <p className="ov-desc">{t('How the project’s {n} tasks are prioritized.', { n: stats.total })}</p>
          <div className="pchart">
            <div className="pchart-axis" style={{ height: BAR_AREA }} aria-hidden="true">
              {ticks.map((tick) => (
                <span key={tick}>{tick}</span>
              ))}
            </div>
            <div className="pchart-cols">
              {stats.byPriority.map((p) => (
                <div className="pcol" key={p.key}>
                  <div className="pcol-bar" style={{ height: BAR_AREA }}>
                    <strong>{p.count}</strong>
                    <i style={{ height: p.count ? (p.count / axisMax) * (BAR_AREA - 24) : 1, background: p.count ? PRIORITY_COLOR[p.key] : 'var(--line)' }} />
                  </div>
                  <span className="pcol-label">
                    <img src={PRIORITY_ICON[p.key]} alt="" width={16} height={16} />
                    {t(PRIORITY_LABEL[p.key])}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
