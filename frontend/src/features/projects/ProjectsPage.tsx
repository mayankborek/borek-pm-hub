import { useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useUrlFilter } from '@/shared/useUrlFilter';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useProjects } from './projectsApi';
import type { Project } from './types';
import emptyIllustration from './assets/empty-projects.jpg';
import { PmIcon } from './pmIcons';
import { STATUS_LABEL, completionOf, formatDate, healthOf } from './projectUi';
import { PROJECT_STATUSES, type ProjectStatus } from './types';
import './projects.css';
import './pmProjects.css';
import '@/features/tasks/tasks.css';
import '@/shared/ui/cardLink.css';

const HEALTH_TONE = { 'On Track': 'good', 'At Risk': 'warn', 'Off Track': 'bad' } as const;

/** "Projects at a glance" cards. Both roles see the projects the backend lets them see. */
function ProjectGrid({ projects, total }: { projects: Project[]; total: number }) {
  const { t } = usePrefs();
  const isPm = useAuth().user?.role === 'pm';
  // In the URL, so the dashboard's "Active projects" card opens this list already filtered.
  const [status, setStatus] = useUrlFilter('status', PROJECT_STATUSES);
  const shown = status ? projects.filter((p) => p.status === status) : projects;
  // Cancelled projects stay listed (to reopen them) but the dashboard does not count them, so neither does the heading.
  const cancelled = isPm ? projects.filter((p) => p.status === 'cancelled').length : 0;
  const heading = !isPm
    ? `${t('My projects')} · ${total}`
    : status
      ? `${t(status === 'active' ? 'Active projects' : STATUS_LABEL[status])} · ${shown.length}`
      : `${t('All projects')} · ${total - cancelled}`;
  return (
    <>
      <div className="pj-bar">
        <h2>{heading}{!status && cancelled > 0 && <small> · {t('{n} cancelled', { n: cancelled })}</small>}</h2>
        <select className="pj-filter" aria-label={t('Filter by status')} value={status} onChange={(e) => setStatus(e.target.value as ProjectStatus | '')}>
          <option value="">{t('All projects')}</option>
          {PROJECT_STATUSES.map((s) => (
            <option key={s} value={s}>{t(STATUS_LABEL[s])}</option>
          ))}
        </select>
      </div>
      <div className="pj-layout">
        <div className="pj-cards">
          {shown.length === 0 && <p className="muted">{t('No projects with this status.')}</p>}
          {shown.map((p) => {
            const eligible = p.task_summary?.total ?? 0;
            const pct = Math.round(completionOf(p));
            const health = healthOf(p);
            const ext = p.type === 'external';
            return (
              <article className={`card pj-card${isPm ? ' card-link-area' : ''}`} key={p.id}>
                <div className="glance-head">
                  <span className="glance-ico"><PmIcon name={ext ? 'briefcase' : 'layers'} /></span>
                  <div>
                    <h3>{p.name}</h3>
                    <p>{ext ? [p.client_organisation?.name, t('Client project')].filter(Boolean).join(' · ') : `Borek · ${t('Internal initiative')}`}</p>
                  </div>
                </div>
                <div className="tags">
                  <span className={`tag ${ext ? 'blue' : ''}`}>{t(ext ? 'External' : 'Internal')}</span>
                  <span className={`tag ${p.status === 'active' ? 'blue' : ''}`}>{t(STATUS_LABEL[p.status])}</span>
                  <span className={`tag ${eligible ? HEALTH_TONE[health] : ''}`}>{t(eligible ? health : 'Unassessed')}</span>
                </div>
                <div className="glance-row"><span>{t('Task completion')}</span><b>{eligible ? `${pct}%` : '—'}</b></div>
                <div className="glance-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={eligible ? pct : undefined} aria-label={t('{name} completion', { name: p.name })}>
                  <i style={{ width: `${eligible ? pct : 0}%` }} />
                </div>
                <p className="glance-note">{eligible ? t('{done} of {total} tasks complete', { done: p.task_summary?.completed ?? 0, total: eligible }) : t('No eligible tasks planned yet')}</p>
                {!!p.task_summary?.overdue && <p className="glance-note"><b>{t(p.task_summary.overdue === 1 ? '{n} task overdue' : '{n} tasks overdue', { n: p.task_summary.overdue })}</b></p>}
                <p className="glance-note">{p.target_end_date ? t('Due {date}', { date: formatDate(p.target_end_date) }) : t('Dates to be planned')}</p>
                <Link className={`pj-open${isPm ? ' card-link-cover' : ''}`} aria-label={`${t('View project')}: ${p.name}`} to={paths.project(p.id)}>{t('View project')} →</Link>
              </article>
            );
          })}
        </div>
      </div>
    </>
  );
}

export function ProjectsPage() {
  const { user } = useAuth();
  const { t } = usePrefs();
  const isPm = user?.role === 'pm';
  const [search, setSearch] = useState('');
  const { data, isPending, isError, refetch, isFetching } = useProjects(search);

  const newButton = isPm && (
    <Link className="btn" to={paths.projectNew}>
      {t('Create New Project')}
    </Link>
  );

  const page = (
    <section className={`page-body task-list-page${isPm ? '' : ' dev-projects'}`}>
      <div className="page-header">
        <div>
          <h1 className="page-title">{t(isPm ? 'Projects' : 'My projects')}</h1>
          <p className="page-desc">{t(isPm ? 'Plan delivery, monitor progress and keep your team aligned.' : 'Projects you can access. Open a project to see its overview and tasks.')}</p>
        </div>
        {newButton}
      </div>

      <div className="toolbar task-filters" hidden={isPm || (data?.total === 0 && !search.trim())}>
        <input
          type="search"
          className="input"
          placeholder={t('Search by name or code')}
          aria-label={t('Search projects')}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {isFetching && !isPending && <span className="muted">{t('Updating…')}</span>}
      </div>

      {isPending ? (
        <LoadingState title="Loading projects" text="Fetching the projects you can access." />
      ) : isError ? (
        <ErrorState title="We couldn’t load your projects" text="Check your connection and try again." onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        search.trim() ? (
          <EmptyState title="No matching projects" text={t('Nothing matches “{q}”. Try a different name or code.', { q: search.trim() })} />
        ) : !isPm ? (
          <section className="state center empty-art">
            <img src={emptyIllustration} alt="" width={254} height={254} />
            <h3>{t('No projects you can access yet')}</h3>
            <p>{t('When you’re added to a project, it will appear here. Create a project or ask a project manager to grant access.')}</p>
          </section>
        ) : (
          <EmptyState
            title="No projects yet"
            text={isPm ? 'Create a project to start tracking work and delivery for your team.' : 'You have not been added to any project yet.'}
            action={newButton || undefined}
          />
        )
      ) : (
        <ProjectGrid projects={data.items} total={data.total} />
      )}
    </section>
  );
  // The PM card styles are scoped to `.shell.pm`; developers sit in their own shell, so they get that scope here.
  return isPm ? page : <div className="shell pm" style={{ display: 'contents' }}>{page}</div>;
}
