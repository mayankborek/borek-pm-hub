import { useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useOutletContext, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { ApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useProject, useProjects } from './projectsApi';
import { ReportLink } from '@/features/portfolioHealth/ProjectName';
import { AllProjectsLink } from '@/features/dashboard/AllProjectsLink';
import { PmIcon } from './pmIcons';
import type { Project } from './types';
import '@/features/changeRequests/changeRequests.css';
import '@/features/reports/reports.css';
import '@/features/tasks/tasks.css';
import './projects.css';
import './pmSettings.css';

export const useProjectContext = () => useOutletContext<Project>();

/** Read-only archive shown in place of the Overview once a project is completed or cancelled. */
function ClosedProject({ project }: { project: Project }) {
  const { t } = usePrefs();
  const role = useAuth().user?.role;
  const showHealth = role === 'pm' || role === 'manager' || role === 'account_manager';
  return (
    <div className="closed">
      <div className="closed-head">
        <h3>{project.name} · {t(project.status === 'cancelled' ? 'Cancelled' : 'Closed')}</h3>
        <p>{t('The final project record is retained for the project team and authorized client users.')}</p>
      </div>
      <div className="closed-arch">
        <h3>{t('Project archive')}</h3>
        <p>{t('Read-only project history')}</p>
        <ul>
          <li>{t('Requirements and acceptance records')}</li>
          <li>{t('Baseline and approved changes')}</li>
          <li>{t('Milestones and completed work')}</li>
          <li>{t('Final report, decisions and product link')}</li>
        </ul>
      </div>
      <div className="closed-acts">
        {showHealth && <ReportLink id={project.id} className="btn secondary" />}
        <Link className="btn secondary" to={paths.projectReports(project.id)}>{t('Open final report')}</Link>
        <Link className="btn" to={paths.projects}>{t('Back to Projects')}</Link>
      </div>
    </div>
  );
}

/** Project name with a chevron that opens a list of the user's projects (Figma project header). */
function ProjectSwitcher({ project }: { project: Project }) {
  const { t } = usePrefs();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const { data } = useProjects();
  const tail = pathname.split('/').slice(3).join('/');
  const others = (data?.items ?? []).filter((p) => p.id !== project.id);
  return (
    <div className="proj-switch">
      <h1 className="page-title">{project.name}</h1>
      {others.length > 0 && (
        <>
          <button type="button" className="proj-switch-btn" aria-label={t('Switch project')} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            <PmIcon name="chevron" />
          </button>
          {open && (
            <ul className="proj-switch-menu">
              {others.map((p) => (
                <li key={p.id}>
                  <Link to={`${paths.project(p.id)}${tail ? `/${tail}` : ''}`} onClick={() => setOpen(false)}>{p.name}</Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

/** Shell for /projects/:projectId/* with the project header and tab navigation. */
export function ProjectLayout() {
  const { projectId = '' } = useParams();
  const { pathname } = useLocation();
  const { user } = useAuth();
  const { t } = usePrefs();
  const { data: project, isPending, error, refetch } = useProject(projectId);

  if (isPending) return <LoadingState title="Loading project" text="Fetching project details." />;
  if (error || !project) {
    // The backend answers 404 for projects the user cannot see, so both cases read the same.
    const missing = error instanceof ApiError && (error.status === 404 || error.status === 403);
    return missing ? (
      <ErrorState
        title="Project not found"
        text="It may have been removed, or you may not have access to it."
        onRetry={undefined}
      />
    ) : (
      <ErrorState title="We couldn’t load this project" text="Check your connection and try again." onRetry={() => void refetch()} />
    );
  }

  const isPm = user?.role === 'pm';
  // Client projects only, and only the Project Managers who lead them (the backend refuses the others).
  const hasDataCenter =
    project.type === 'external' && !!project.members?.some((m) => m.user_id === user?.id && m.project_role === 'project_lead');
  const closed = project.status === 'completed' || project.status === 'cancelled';
  const tabs = [
    { label: 'Overview', to: paths.project(projectId), end: true },
    { label: 'Backlog', to: paths.projectList(projectId) },
    { label: 'Board', to: paths.projectBoard(projectId) },
    ...(isPm
      ? [
          { label: 'Change Requests', to: paths.projectChangeRequests(projectId) },
          { label: 'Milestones', to: paths.projectMilestones(projectId) },
          { label: 'Reports', to: paths.projectReports(projectId) },
          ...(hasDataCenter ? [{ label: 'Data Management Center', to: paths.projectDataCenter(projectId) }] : []),
          { label: 'Project Offer', to: paths.projectOffer(projectId) },
          { label: 'Settings', to: paths.projectSettings(projectId) },
        ]
      : []),
  ];

  const page = (
    <div className="project-page">
      <div className="project-head">
        {isPm && <AllProjectsLink to={paths.projects} />}
        <div className="page-header">
          <div>
            <div className="proj-eyebrow">{isPm ? (project.type === 'internal' ? t('Internal project') : t('External project')) : (project.type === 'internal' ? t('Internal') : t('External'))}</div>
            <ProjectSwitcher project={project} />
          </div>
        </div>
        <nav className="tabs" aria-label={t('Project')}>
          {tabs.map((tab) => (
            <NavLink key={tab.to} to={tab.to} end={tab.end} className={({ isActive }) => (isActive ? 'tab active' : 'tab')}>
              {t(tab.label)}
            </NavLink>
          ))}
        </nav>
      </div>
      {closed && pathname === paths.project(projectId) ? <ClosedProject project={project} /> : <Outlet context={project} />}
    </div>
  );
  // The PM page styles are scoped to `.shell.pm`; developers sit in their own shell, so the pages get that scope here.
  return isPm ? page : <div className="shell pm" style={{ display: 'contents' }}>{page}</div>;
}
