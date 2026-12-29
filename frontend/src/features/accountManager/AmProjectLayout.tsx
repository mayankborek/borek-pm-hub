import { Link, NavLink, Outlet, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useClientPortal } from '@/features/client/clientPortalApi';
import type { ProjectContext } from '@/features/client/ClientProjectLayout';
import { EmptyCard, PortalPending } from '@/features/client/ui';
import { ProjectSwitcher } from '@/features/projects/ProjectSwitcher';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import { AmProjectActions } from './AmProjectActions';
import { HealthChip } from './AmProjectParts';
import '@/features/client/clientPortal.css';
import '@/features/admin/adminLegacy.css';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/dashboard/pmList.css';
import '@/features/projects/projects.css';
import '@/features/projects/pmProject.css';
import './amDesk.css';

/** Project header in the PM's style (projects/ProjectLayout): title, status line and the Overview / Reports / Data Management Center / Project Offer / Stakeholders tabs. */
export function AmProjectLayout() {
  const { projectId } = useParams();
  const { t } = usePrefs();
  const query = useClientPortal();
  const { data } = query;
  if (!data) return <PortalPending query={query} />;

  const project = data.projects.find((p) => p.id === projectId);
  if (!project) {
    return (
      <EmptyCard
        title="Project not found"
        text="This project does not exist or has not been shared with you."
        action={<Link to={paths.amProjects}>{t('Projects')}</Link>}
      />
    );
  }
  const tabs: [string, string, boolean?][] = [
    [paths.amProject(project.id), 'Overview', true],
    // Backlog tab hidden (Rina, 10.12.2026); the backlog route still works. No Board (Mayank, 11.12.2026).
    [paths.amReports(project.id), 'Reports'],
    // Client projects only: the server refuses both on internal projects.
    ...(project.internal
      ? []
      : ([[paths.amDataCenter(project.id), 'Data Management Center'], [paths.amOffer(project.id), 'Project Offer']] as [string, string][])),
    [paths.amStakeholders(project.id), 'Stakeholders'],
  ];

  return (
    <div className="shell pm" style={{ display: 'contents' }}>
    <div className="am-page project-page pm-project am-project">
      <div className="project-head pm-desk">
        <div className="page-header">
          <div>
            <ProjectSwitcher current={project} projects={data.projects} to={paths.amProject} />
            <p className="am-project-meta">
              <span className={`workdesk-status${project.status === 'active' ? ' is-in_progress' : ''}`}>{t(STATUS_LABEL[project.status ?? 'planned'])}</span>
              <HealthChip health={project.health} />
              {[t(project.internal ? 'Internal' : 'External'), project.organisation].filter(Boolean).join(' · ')}
            </p>
          </div>
          {/* Internal projects are read only for Account Managers: nothing to join there. */}
          {!project.internal && <AmProjectActions projectId={project.id} />}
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
