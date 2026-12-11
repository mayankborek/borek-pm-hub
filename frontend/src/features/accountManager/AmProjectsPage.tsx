import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { longDate } from '@/features/client/format';
import { useClientPortal } from '@/features/client/clientPortalApi';
import { HEALTH_LABEL } from '@/features/client/labels';
import { Icon } from '@/features/client/icons';
import { EmptyCard, PortalPending } from '@/features/client/ui';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import '@/features/client/clientScreens.css';

/** Projects (design.html): one card per project. */
export function AmProjectsPage() {
  const { t, lang } = usePrefs();
  const query = useClientPortal();
  const { data } = query;
  if (!data) return <PortalPending query={query} />;

  const { projects, organisation } = data;
  if (!projects.length) return <EmptyCard />;

  return (
    <div className="cp">
      <section className="cx-welcome">
        <h1>{t('Projects')}</h1>
      </section>
      <div className="cx-sec">
        <h2>{t('All projects · {n}', { n: projects.length })}</h2>
      </div>
      <section className="cx-proj-grid">
        {projects.map((p) => {
          const external = Boolean(p.organisation);
          // FE-58: the project's own status and the server's task counts, not the published status-report progress.
          const stats = p.taskStats;
          const completion = stats?.progress_percent ?? null;
          return (
            <article className="cx-card cx-pcard" key={p.id}>
              <div className="cx-hd">
                <span className="cx-picon"><Icon name={external ? 'briefcase' : 'layers'} className="cx-ico cx-22" strokeWidth={1.6} /></span>
                <div>
                  <h3><Link to={paths.amProject(p.id)}>{p.name}</Link></h3>
                  <div className="cx-co">{p.organisation ?? organisation}</div>
                </div>
              </div>
              <div className="cx-tags">
                <span className="cx-tag">{t(external ? 'External' : 'Internal')}</span>
                <span className="cx-tag">{t(p.status ? STATUS_LABEL[p.status] : 'Planned')}</span>
                <span className={`cx-tag cx-${p.health ?? 'none'}`}>{t(HEALTH_LABEL[p.health ?? 'none'])}</span>
              </div>
              <div className="cx-prow"><span>{t('Task completion')}</span><b>{completion ?? '–'}{completion !== null && '%'}</b></div>
              <div className="cx-bar" role="progressbar" aria-valuenow={completion ?? undefined} aria-valuemin={0} aria-valuemax={100}>
                <i style={{ width: `${completion ?? 0}%` }} />
              </div>
              <p className="cx-note">{stats?.total ? t('{a} of {b} tasks complete', { a: stats.completed, b: stats.total }) : t('No eligible tasks planned yet')}</p>
              <p className="cx-due">{p.dueDate ? t('Due {date}', { date: longDate(lang, p.dueDate) }) : t('Dates to be planned')}</p>
            </article>
          );
        })}
      </section>
    </div>
  );
}
