import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useUrlFilter } from '@/shared/useUrlFilter';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import { PROJECT_STATUSES, type ProjectStatus } from '@/features/projects/types';
import { usePortalPaths } from './portalPaths';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { longDate, pct } from './format';
import { nextMilestone, useClientPortal } from './clientPortalApi';
import { HEALTH_LABEL } from './labels';
import { Icon } from './icons';
import { EmptyCard, PortalPending } from './ui';
import './clientScreens.css';
import '@/shared/ui/cardLink.css';

/** Clients: finished or not, by published progress. Managers: the project's own status, as on their dashboard. */
export function ClientProjectsPage() {
  const pp = usePortalPaths();
  const { t, lang } = usePrefs();
  const query = useClientPortal();
  const [filter, setFilter] = useUrlFilter('status', PROJECT_STATUSES);
  const [search, setSearch] = useState('');
  const { data } = query;
  if (!data) return <PortalPending query={query} />;

  const { projects, today } = data;
  if (!projects.length) return <EmptyCard />;

  const statusOf = (p: (typeof projects)[number]): ProjectStatus => p.status ?? ((p.progress ?? 0) >= 100 ? 'completed' : 'active');
  const count = (s: ProjectStatus) => projects.filter((p) => statusOf(p) === s).length;
  const staff = projects.some((p) => p.status);
  const q = search.trim().toLowerCase();
  const shown = projects
    .filter((p) => !filter || statusOf(p) === filter)
    .filter((p) => !q || p.name.toLowerCase().includes(q) || p.code.toLowerCase().includes(q));
  const chips: { key: ProjectStatus | ''; label: string; n: number }[] = [
    { key: '', label: 'All projects', n: projects.length },
    ...PROJECT_STATUSES
      .filter((s) => (staff ? count(s) > 0 || filter === s : s === 'active' || s === 'completed'))
      .map((s) => ({ key: s, label: s === 'active' ? 'Active' : STATUS_LABEL[s], n: count(s) })),
  ];

  return (
    <>
      <section className="cx-ph">
        <div>
          <h1>{t('Your projects')}</h1>
          <p>{t('View and track all your projects with Borek.')}</p>
        </div>
        <span className="cx-badge">{t('{n} active projects', { n: count('active') })}</span>
      </section>

      <div className="cx-filters">
        {chips.map(({ key, label, n }) => (
          <button key={key} type="button" className="cx-chip" aria-pressed={filter === key} onClick={() => setFilter(key)}>
            {t(label)} · {n}
          </button>
        ))}
        <label className="cx-search">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('Search projects by name or ID…')}
            aria-label={t('Search projects')}
          />
        </label>
      </div>

      <section className="cx-plist">
        {shown.map((p) => {
          const next = nextMilestone(p, today);
          return (
            <article className="cx-card cx-pr card-link-area" key={p.id}>
              <div className="cx-hd">
                <span className="cx-picon"><Icon name="briefcase" className="cx-ico cx-22" strokeWidth={1.6} /></span>
                <div>
                  <h3><Link className="card-link-cover" to={pp.project(p.id)} style={{ color: 'inherit', textDecoration: 'none' }}>{p.name}</Link></h3>
                  <div className="cx-id">{p.code} · {p.category}</div>
                </div>
              </div>
              <span className={`cx-status cx-${p.health ?? 'none'}`}>{t(HEALTH_LABEL[p.health ?? 'none'])}</span>
              <div className="cx-meta">
                <div><div className="cx-k">{t('Project Manager')}</div><div className="cx-v">{p.projectManager ?? p.publishedBy?.name ?? '–'}</div></div>
                <div><div className="cx-k">{t('Next milestone')}</div><div className="cx-v">{next ? next.name : '–'}</div></div>
                <div><div className="cx-k">{t('Target completion')}</div><div className="cx-v">{longDate(lang, p.dueDate)}</div></div>
                <div className="cx-pg">
                  <div className="cx-k"><span>{t('Project progress')}</span><b>{pct(p.progress)}</b></div>
                  <div className="cx-bar" role="progressbar" aria-valuenow={p.progress ?? undefined} aria-valuemin={0} aria-valuemax={100}>
                    <i style={{ width: `${p.progress ?? 0}%` }} />
                  </div>
                </div>
              </div>
              <hr />
              <div className="cx-ft">
                <span>{t('Start date: {date}', { date: longDate(lang, p.startDate) })}</span>
                <Link className="cx-btn" to={pp.project(p.id)}>
                  {t('View project')} <Icon name="arrow" />
                </Link>
              </div>
            </article>
          );
        })}
        {!shown.length && <p className="cx-none">{t('No projects match your search.')}</p>}
      </section>
    </>
  );
}
