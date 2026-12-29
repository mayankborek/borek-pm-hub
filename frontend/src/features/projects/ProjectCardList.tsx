import { useState } from 'react';
import { Link } from 'react-router-dom';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ListPager, usePaged } from '@/features/admin/AdminUi';
import { longDate } from '@/features/client/format';
import { Icon } from '@/features/client/icons';
import { HEALTH_LABEL } from '@/features/client/labels';
import type { ClientHealth } from '@/features/client/types';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import type { ProjectStatus } from '@/features/projects/types';
import { useUrlFilter } from '@/shared/useUrlFilter';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/dashboard/pmList.css';
import '@/features/developer/developerProjects.css';
import '@/features/accountManager/amDesk.css';

const TYPES = ['external', 'internal'] as const;
const HEALTH_TONE: Record<ClientHealth, string> = { on_track: 'good', at_risk: 'risk', off_track: 'late' };

export interface ListProject {
  id: string;
  code: string;
  name: string;
  /** The project's page for the signed-in role. */
  to: string;
  organisation?: string;
  /** Left out for clients: they have no internal projects, so the type is not shown. */
  internal?: boolean;
  /** The line under the name; else the client and the type. */
  subtitle?: string;
  status: ProjectStatus;
  health: ClientHealth | null;
  dueDate: string | null;
  percent: number | null;
  /** Task counts under the bar; `note` instead where the viewer sees no tasks. */
  tasks?: { total: number; completed: number; overdue: number };
  note?: string;
}

const typeOf = (p: ListProject) => (p.internal ? 'internal' : 'external');

/** The project cards with search, status and type filters and paging. */
export function ProjectList({ projects, statuses, progressLabel }: { projects: ListProject[]; statuses: ProjectStatus[]; progressLabel: string }) {
  const { t } = usePrefs();
  const [q, setQ] = useState('');
  // In the URL, so the dashboard's "Active projects" card opens this list already filtered.
  const [status, setStatus] = useUrlFilter('status', statuses);
  const [type, setType] = useState<(typeof TYPES)[number] | ''>('');
  const typed = projects.some((p) => p.internal !== undefined);
  const searchLabel = t(typed ? 'Search project, code or client' : 'Search project or code');
  const needle = q.trim().toLowerCase();
  const found = projects.filter(
    (p) =>
      (!status || p.status === status) &&
      (!type || typeOf(p) === type) &&
      (!needle || [p.name, p.code, p.organisation ?? ''].some((v) => v.toLowerCase().includes(needle))),
  );
  const paged = usePaged(found);
  const { shown, setPage } = paged;
  const clearFilters = () => {
    setQ('');
    setStatus('');
    setType('');
    setPage(1);
  };

  return (
    <section className="workdesk pm-desk pm-list am-desk dev-catalog" aria-labelledby="projects-title">
      <header className="workdesk-heading">
        <h2 id="projects-title">{t('Projects')}</h2>
        <div className="pm-list-tools">
          <label className="workdesk-search">
            <Icon name="search" />
            <input type="search" placeholder={searchLabel} aria-label={searchLabel} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
          </label>
          <select value={status} aria-label={t('Filter by status')} onChange={(e) => { setStatus(e.target.value as typeof status); setPage(1); }}>
            <option value="">{t('All statuses')}</option>
            {statuses.map((s) => <option key={s} value={s}>{t(STATUS_LABEL[s])} ({projects.filter((p) => p.status === s).length})</option>)}
          </select>
          {typed && (
            <select value={type} aria-label={t('Filter by type')} onChange={(e) => { setType(e.target.value as typeof type); setPage(1); }}>
              <option value="">{t('All types')}</option>
              {TYPES.map((v) => <option key={v} value={v}>{t(v === 'external' ? 'External' : 'Internal')} ({projects.filter((p) => typeOf(p) === v).length})</option>)}
            </select>
          )}
        </div>
      </header>
      {!found.length ? (
        <div className="workdesk-list workdesk-empty">
          <h3>{t(projects.length ? 'No projects match your filters.' : 'No projects yet')}</h3>
          {projects.length > 0 && <button type="button" onClick={clearFilters}>{t('Clear filters')}</button>}
        </div>
      ) : (
        <div className="dev-catalog-grid">{shown.map((p) => <ProjectCard key={p.id} p={p} progressLabel={progressLabel} />)}</div>
      )}
      <ListPager paged={paged} label="Showing {from}–{to} of {total} projects" />
    </section>
  );
}

function ProjectCard({ p, progressLabel }: { p: ListProject; progressLabel: string }) {
  const { t, lang } = usePrefs();
  const { percent, status, tasks } = p;
  return (
    <article className="dev-project-tile">
      <div className="dev-project-top">
        <span className="dev-project-symbol" aria-hidden="true"><Icon name={p.internal ? 'layers' : 'briefcase'} /></span>
        <span className="dev-project-code">{p.code}</span>
        <span className={`dev-project-health is-${p.health ? HEALTH_TONE[p.health] : 'neutral'}`}><i aria-hidden="true" />{t(HEALTH_LABEL[p.health ?? 'none'])}</span>
      </div>
      <h3><Link to={p.to}>{p.name}</Link></h3>
      <p className="dev-project-client">{p.subtitle ?? [p.organisation, t(p.internal ? 'Internal' : 'External')].filter(Boolean).join(' · ')}</p>
      <div className="dev-project-progress-label"><span>{t(progressLabel)}</span><strong>{percent === null ? '—' : `${percent}%`}</strong></div>
      <div className="dev-project-progress" role="progressbar" aria-label={t('{name} completion', { name: p.name })} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent ?? undefined}><i style={{ width: `${percent ?? 0}%` }} /></div>
      <div className="dev-project-task-note">
        <span>{p.note ?? (tasks?.total ? t('{done} of {total} tasks complete', { done: tasks.completed, total: tasks.total }) : t('No eligible tasks planned yet'))}</span>
        {tasks && tasks.overdue > 0 && <span className="dev-project-overdue">{t(tasks.overdue === 1 ? '{n} task overdue' : '{n} tasks overdue', { n: tasks.overdue })}</span>}
      </div>
      <footer>
        <div>
          <span className={`dev-project-status is-${status}`}>{t(STATUS_LABEL[status])}</span>
          <span className="dev-project-date">{p.dueDate ? t('Due {date}', { date: longDate(lang, p.dueDate) }) : t('Dates to be planned')}</span>
        </div>
        <span className="dev-project-open" aria-hidden="true"><Icon name="arrow" /></span>
      </footer>
    </article>
  );
}
