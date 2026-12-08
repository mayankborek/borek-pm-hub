import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { nextMilestone } from '@/features/client/clientPortalApi';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { dayMonth } from '@/features/client/format';
import { PRIORITIES, PRIORITY_COLOR, PRIORITY_LABEL, statusColor, statusNames } from '@/features/accountManager/amWork';
import { useProject, useUpdateProject } from '@/features/projects/projectsApi';
import type { ProjectStatus } from '@/features/projects/types';
import './managerOverview.css';

const WEEK = 7 * 86_400_000;
const PLOT = 205;

/** Lifecycle steps shown in the status tracker; a cancelled project reaches none of them. */
const STEPS: { status: ProjectStatus; label: string }[] = [
  { status: 'planned', label: 'Planned' },
  { status: 'active', label: 'In progress' },
  { status: 'on_hold', label: 'On hold' },
  { status: 'completed', label: 'Completed' },
];

const KEY_ICON: Record<string, string> = {
  highest: 'm3 7 4-4 4 4M3 12l4-4 4 4',
  high: 'm3 9 4-4 4 4',
  medium: 'M2 5h10M2 9h10',
  low: 'm3 5 4 4 4-4',
  lowest: 'm3 2 4 4 4-4M3 7l4 4 4-4',
};

/** Manager project overview, laid out like project-overview.html. */
export function ManagerOverviewPage() {
  const { project, today } = useProjectContext();
  const { t, lang } = usePrefs();
  const [showDone, setShowDone] = useState(false);
  const [menu, setMenu] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const { data: detail } = useProject(project.id);
  const update = useUpdateProject(project.id);
  const next = nextMilestone(project, today);

  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !menuRef.current?.contains(e.target as Node)) setMenu(false);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', close);
    };
  }, [menu]);

  const stats = useMemo(() => {
    const work = project.workItems ?? [];
    const done = work.filter((w) => w.done).length;
    const open = work.filter((w) => !w.done);
    const weekEnd = new Date(Date.parse(today) + WEEK).toISOString().slice(0, 10);
    return {
      total: work.length,
      done,
      open: open.length,
      percent: work.length ? Math.round((done / work.length) * 100) : 0,
      due: open.filter((w) => w.dueDate && w.dueDate >= today && w.dueDate < weekEnd).length,
      slices: statusNames(work).map((name) => ({ name, count: work.filter((w) => w.status === name).length })),
      byPriority: PRIORITIES.map((p) => ({ key: p, count: work.filter((w) => w.priority === p).length })),
    };
  }, [project, today]);

  const visible = stats.slices.filter((s) => showDone || s.name !== 'Done');
  const activeTotal = stats.slices.filter((s) => s.name !== 'Done').reduce((n, s) => n + s.count, 0);
  const barMax = Math.max(1, ...visible.map((s) => s.count));
  const axisMax = Math.max(15, Math.ceil(Math.max(0, ...stats.byPriority.map((p) => p.count)) / 5) * 5);
  const ticks = [axisMax, (axisMax * 2) / 3, axisMax / 3, 0].map(Math.round);
  const current = STEPS.findIndex((s) => s.status === detail?.status);

  const choose = (status: ProjectStatus) => {
    setMenu(false);
    if (detail && status !== detail.status) update.mutate({ input: { status } as never, version: detail.version });
  };

  return (
    <div className="mo">
      <section className="mo-stats">
        <article className="mo-card mo-stat"><p>{t('Open tasks')}</p><strong>{stats.open}</strong><p>{t('{n} due this week', { n: stats.due })}</p></article>
        <article className="mo-card mo-stat"><p>{t('Progress')}</p><strong>{stats.percent}%</strong><p>{t('{done} of {total} tasks complete', { done: stats.done, total: stats.total })}</p></article>
        <article className="mo-card mo-stat"><p className="mo-done">{t('Completed')}</p><strong>{stats.done}</strong><p>{t('Completed tasks')}</p></article>
        <article className="mo-card mo-stat"><p>{t('Team members')}</p><strong>{project.teamSize ?? '—'}</strong></article>
      </section>

      <section className="mo-row">
        <article className="mo-card mo-milestone">
          <div>
            <h3>{t('Next milestone')}</h3>
            <p>{next ? `${next.name} · ${dayMonth(lang, next.dueDate)}` : t('Not set')}</p>
          </div>
          <Link to={paths.managerMilestones(project.id)}>{t('View milestones')}</Link>
        </article>

        <article className="mo-card mo-status">
          <h3>{t('Project status')}</h3>
          <div ref={menuRef}>
            <button type="button" className="mo-change" aria-expanded={menu} disabled={!detail || update.isPending} onClick={() => setMenu((v) => !v)}>
              {t('Change status')}
            </button>
            {menu && (
              <div className="mo-menu">
                {STEPS.map((s) => <button key={s.status} type="button" onClick={() => choose(s.status)}>{t(s.label)}</button>)}
              </div>
            )}
          </div>
          <div className="mo-steps">
            <div className="mo-track" />
            {current > 0 && <div className="mo-fill" style={{ width: `calc((100% - 16px) * ${current / (STEPS.length - 1)})` }} />}
            {STEPS.map((s, i) => (
              <div key={s.status} className={`mo-step${i === 0 ? ' first' : i === STEPS.length - 1 ? ' last' : ''}${i <= current ? ' reached' : ''}${i === current ? ' current' : ''}`}>
                <i />{t(s.label)}
              </div>
            ))}
          </div>
        </article>
      </section>

      <section className="mo-row">
        <article className="mo-card mo-panel" aria-label={t('Tasks by status')}>
          <h3>{t('Tasks by status')}</h3>
          <div className="mo-summary mo-sub">
            <p>{t('{active} active tasks · {done} done', { active: activeTotal, done: stats.done })}</p>
            <label><input type="checkbox" checked={showDone} onChange={(e) => setShowDone(e.target.checked)} /> {t('Done')}</label>
          </div>
          <ul className="mo-bars">
            {visible.map((s) => (
              <li key={s.name}>
                <span>{t(s.name)}</span>
                <div><em style={{ width: `${(s.count / barMax) * 100}%`, background: statusColor(s.name) }} /></div>
                <b>{s.count}</b>
              </li>
            ))}
          </ul>
        </article>

        <article className="mo-card mo-panel" aria-label={t('Tasks by priority')}>
          <h3>{t('Tasks by priority')}</h3>
          <p className="mo-sub mo-lead">{t('How the project’s {n} tasks are prioritized.', { n: stats.total })}</p>
          <div className="mo-chart">
            <div className="mo-axis" aria-hidden="true">
              {ticks.map((tick) => <span key={tick} style={{ bottom: (tick / axisMax) * PLOT }}>{tick}</span>)}
            </div>
            <div className="mo-columns">
              {stats.byPriority.map((p) => (
                <div className="mo-col" key={p.key}>
                  <div className="mo-plot">
                    <b>{p.count}</b>
                    <em className={p.count ? undefined : 'zero'} style={{ height: p.count ? (p.count / axisMax) * PLOT : undefined, background: p.count ? PRIORITY_COLOR[p.key] : undefined }} />
                  </div>
                  <div className="mo-key">
                    <svg viewBox="0 0 14 14" stroke={PRIORITY_COLOR[p.key]}><path d={KEY_ICON[p.key]} /></svg>
                    {t(PRIORITY_LABEL[p.key])}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </article>
      </section>
    </div>
  );
}
