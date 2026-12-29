import { Link, NavLink, Outlet, useOutletContext, useParams } from 'react-router-dom';
import { HealthChip } from '@/features/accountManager/AmProjectParts';
import { ProjectSwitcher } from '@/features/projects/ProjectSwitcher';
import { usePortalPaths } from './portalPaths';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useClientPortal } from './clientPortalApi';
import type { ClientProject } from './types';
import { longDate } from './format';
import { EmptyCard, PortalPending } from './ui';
import './clientScreens.css';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/projects/projects.css';
import '@/features/projects/pmProject.css';
import '@/features/accountManager/amDesk.css';

export interface ProjectContext {
  project: ClientProject;
  today: string;
}

export const useProjectContext = () => useOutletContext<ProjectContext>();

/** Project title and the Overview / Milestones / Reports / Data Management Center / Change Requests / Contacts tabs. */
export function ClientProjectLayout() {
  const pp = usePortalPaths();
  const { projectId } = useParams();
  const { t, lang } = usePrefs();
  const query = useClientPortal();
  const { data } = query;
  if (!data) return <PortalPending query={query} />;

  const project = data.projects.find((p) => p.id === projectId);
  if (!project) {
    return (
      <EmptyCard
        title="Project not found"
        text="This project does not exist or has not been shared with you."
        action={<Link to={pp.projects}>{t('Projects')}</Link>}
      />
    );
  }

  const tabs: [string, string, boolean?][] = [
    [pp.project(project.id), 'Overview', true],
    [pp.milestones(project.id), 'Milestones'],
    [pp.reports(project.id), 'Reports'],
    ...(project.internal ? [] : ([[pp.dataCenter(project.id), 'Data Management Center']] as [string, string][])),
    [pp.changeRequests(project.id), 'Change Requests'],
    [pp.people(project.id), 'Contacts'],
  ];

  return (
    <div className="shell pm" style={{ display: 'contents' }}>
      <div className="project-page pm-project am-project">
        <div className="project-head pm-desk">
          <div className="page-header">
            <div>
              <ProjectSwitcher current={project} projects={data.projects} to={pp.project} />
              <p className="am-project-meta">
                <HealthChip health={project.health} />
                {project.dueDate && t('Due {date}', { date: longDate(lang, project.dueDate) })}
              </p>
            </div>
          </div>
          <nav className="tabs" aria-label={t('Project sections')}>
            {tabs.map(([to, label, end]) => (
              <NavLink key={to} to={to} end={end} className={({ isActive }) => (isActive ? 'tab active' : 'tab')}>{t(label)}</NavLink>
            ))}
          </nav>
        </div>
        <Outlet context={{ project, today: data.today } satisfies ProjectContext} />
      </div>
    </div>
  );
}
