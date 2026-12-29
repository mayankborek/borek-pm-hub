import { Link, NavLink, Outlet, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { HealthChip } from '@/features/accountManager/AmProjectParts';
import { useClientPortal } from '@/features/client/clientPortalApi';
import type { ProjectContext } from '@/features/client/ClientProjectLayout';
import { EmptyCard, PortalPending } from '@/features/client/ui';
import { ProjectSwitcher } from '@/features/projects/ProjectSwitcher';
import { useProject } from '@/features/projects/projectsApi';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import '@/features/client/clientPortal.css';
import '@/features/admin/adminLegacy.css';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/dashboard/pmList.css';
import '@/features/projects/projects.css';
import '@/features/projects/pmProject.css';
import '@/features/accountManager/amDesk.css';

/** A Manager's project: the Account Manager's header and page style (AmProjectLayout) with the Manager's tabs. */
export function ManagerProjectLayout() {
  const { projectId = '' } = useParams();
  const { t } = usePrefs();
  const query = useClientPortal();
  const { data: detail } = useProject(projectId);
  const { data } = query;
  if (!data) return <PortalPending query={query} />;

  const project = data.projects.find((p) => p.id === projectId);
  if (!project) {
    return (
      <EmptyCard
        title="Project not found"
        text="This project does not exist or has not been shared with you."
        action={<Link to={paths.managerProjects}>{t('Projects')}</Link>}
      />
    );
  }
  const status = detail?.status ?? project.status ?? 'planned';
  // The server decides what each role may open; every tab of the project is listed.
  const tabs: [string, string, boolean?][] = [
    [paths.managerProject(project.id), 'Overview', true],
    // Managers work the Backlog and the Board like a PM (Rina, CR 7 follow-up); milestones and change requests have their own pages.
    [paths.managerBacklog(project.id), 'Backlog'],
    [paths.managerBoard(project.id), 'Board'],
    [paths.managerReports(project.id), 'Reports'],
    ...(project.internal ? [] : ([[paths.managerDataCenter(project.id), 'Data Management Center']] as [string, string][])),
    [paths.managerOffer(project.id), 'Project Offer'],
    [paths.managerStakeholders(project.id), 'Stakeholders'],
  ];

  return (
    <div className="shell pm" style={{ display: 'contents' }}>
      <div className="project-page pm-project am-project">
        <div className="project-head pm-desk">
          <div className="page-header">
            <div>
              <ProjectSwitcher current={project} projects={data.projects} to={paths.managerProject} />
              <p className="am-project-meta">
                <span className={`workdesk-status${status === 'active' ? ' is-in_progress' : ''}`}>{t(STATUS_LABEL[status])}</span>
                <HealthChip health={project.health} />
                {[t(project.internal ? 'Internal' : 'External'), project.organisation, project.category].filter(Boolean).join(' · ')}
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
