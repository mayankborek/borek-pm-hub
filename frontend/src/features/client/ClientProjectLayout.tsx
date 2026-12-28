import { Fragment, useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useOutletContext, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { usePortalPaths } from './portalPaths';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useClientPortal } from './clientPortalApi';
import type { ClientProject } from './types';
import { Icon } from './icons';
import { EmptyCard, PortalPending } from './ui';
import { AllProjectsLink } from '@/features/dashboard/AllProjectsLink';
import './clientScreens.css';
import '@/features/manager/managerOverview.css';

export interface ProjectContext {
  project: ClientProject;
  today: string;
}

export const useProjectContext = () => useOutletContext<ProjectContext>();

/** Project name with a menu to jump to another shared project. */
function ProjectSwitcher({ current, projects }: { current: ClientProject; projects: ClientProject[] }) {
  const pp = usePortalPaths();
  const { t } = usePrefs();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', close);
    };
  }, [open]);

  return (
    <h1 className="cx-h-proj" ref={ref}>
      <button type="button" aria-haspopup="true" aria-expanded={open} aria-label={t('Switch project')} onClick={() => setOpen((v) => !v)}>
        {current.name} <Icon name="chevron" className="cx-ico" strokeWidth={2} />
      </button>
      {open && (
        <nav className="cx-switch" aria-label={t('Projects')}>
          {projects.map((p) => (
            <Link key={p.id} to={pp.project(p.id)} aria-current={p.id === current.id} onClick={() => setOpen(false)}>
              {p.name}
            </Link>
          ))}
        </nav>
      )}
    </h1>
  );
}

/** Project title and the Overview / Milestones / Reports / Data Management Center / Change Requests / Contacts tabs. */
export function ClientProjectLayout() {
  const pp = usePortalPaths();
  const role = useAuth().user?.role;
  const isAm = role === 'account_manager';
  const isManager = role === 'manager';
  const { projectId } = useParams();
  const { pathname } = useLocation();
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
        action={<Link to={pp.projects}>{t('Projects')}</Link>}
      />
    );
  }

  type Tab = [string, string, boolean?];
  const allTabs: Tab[] = isAm
    ? [
        [pp.project(project.id), 'Overview', true],
        [pp.reports(project.id), 'Reports'],
        [paths.amOffer(project.id), 'Project Offer'],
        [pp.people(project.id), 'Stakeholders'],
      ]
    : [
        [pp.project(project.id), 'Overview', true],
        // Managers work the Backlog and the Board like a PM (Rina, CR 7 follow-up)
        ...(isManager ? ([[paths.managerBacklog(project.id), 'Backlog'], [paths.managerBoard(project.id), 'Board']] as Tab[]) : []),
        // Account Managers and Managers read milestones on Project Health
        ...(isManager ? [] : ([[pp.milestones(project.id), 'Milestones']] as Tab[])),
        [pp.reports(project.id), 'Reports'],
        ...(project.internal ? [] : ([[pp.dataCenter(project.id), 'Data Management Center']] as Tab[])),
        // The offer of the project: the Manager views and uploads it (client users never see this tab)
        ...(isManager ? ([[paths.managerOffer(project.id), 'Project Offer']] as Tab[]) : []),
        // Managers use the Change Requests tab of the Dashboard instead of a per-project tab
        ...(isManager ? [] : ([[pp.changeRequests(project.id), 'Change Requests']] as Tab[])),
        [pp.people(project.id), isManager ? 'Stakeholders' : 'Contacts'],
      ];
  // The server decides what each role may open; every tab of the project is listed.
  const tabs = allTabs;

  // The manager shell is not inside the client portal's `.cp` scope, which the switcher menu and button reset rely on.
  const Wrap = isManager ? 'div' : Fragment;
  // A Manager's Backlog, Board and Reports are the PM screens: they sit outside the portal's `.cp` scope,
  // which resets margins and fonts for the portal's own pages.
  const pmScreen = isManager && /\/(list|board|reports)(\/|$)/.test(pathname.slice(paths.managerProject(project.id).length));
  const outlet = <Outlet context={{ project, today: data.today } satisfies ProjectContext} />;
  return (
    <>
      <Wrap {...(isManager ? { className: 'cp mo-head' } : {})}>
        {isManager && <AllProjectsLink to={pp.projects} />}
        {isManager && <p className="mo-eyebrow">{project.category}</p>}
        <ProjectSwitcher current={project} projects={data.projects} />
        <nav className="cx-tabs" aria-label={t('Project sections')}>
          {tabs.map(([to, label, end]) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => (isActive ? 'cx-on' : undefined)}>
              {t(label)}
            </NavLink>
          ))}
        </nav>
        {!pmScreen && outlet}
      </Wrap>
      {pmScreen && outlet}
    </>
  );
}
