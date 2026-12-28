import { useEffect, useState } from 'react';
import { Link, NavLink, useLocation, useMatch, useNavigate } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import borekLogo from '@/assets/borek-solutions-nav-white.svg';
import { useClientPortal } from './clientPortalApi';
import { Icon, type IconName } from './icons';

/** Compact global navigation with an optional set of selected-project shortcuts. */
export function ClientSidebar() {
  const { user, signOut } = useAuth();
  const { t } = usePrefs();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const routeProject = useMatch('/client/projects/:projectId/*')?.params.projectId;
  const portal = useClientPortal();
  const [lastProject, setLastProject] = useState('');
  const [projectExpanded, setProjectExpanded] = useState(true);
  const [expanded, setExpanded] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [logoutError, setLogoutError] = useState('');
  const projects = portal.data?.projects ?? [];
  const selected = projects.find((project) => project.id === (routeProject ?? lastProject)) ?? (!routeProject ? projects[0] : undefined);

  useEffect(() => {
    setExpanded(false);
  }, [pathname]);

  useEffect(() => {
    if (routeProject) setLastProject(routeProject);
  }, [routeProject]);

  if (!user) return null;

  const logout = async () => {
    if (leaving) return;
    setLeaving(true);
    setLogoutError('');
    try {
      await signOut();
      navigate(paths.clientLogin, { replace: true });
    } catch (error) {
      setLogoutError(describeApiError(error, t('Could not sign out. Please try again.')));
      setLeaving(false);
    }
  };

  const navLink = (to: string, label: string, icon: IconName, end = false) => (
    <NavLink key={to} to={to} end={end} onClick={() => setExpanded(false)} className={({ isActive }) => `client-nav-link${isActive ? ' is-active' : ''}`}>
      <Icon name={icon} className="client-nav-icon" />
      <span>{t(label)}</span>
    </NavLink>
  );

  return (
    <aside className={`sidebar client-sidebar${expanded ? ' is-expanded' : ''}`} aria-label={t('Client navigation')}>
      <div className="client-sidebar-head">
        <Link className="client-sidebar-brand" to={paths.clientHome} aria-label={t('Borek Flow home')} onClick={() => setExpanded(false)}>
          <img className="logo" src={borekLogo} alt="Borek Solutions Group" />
        </Link>
        <button className="client-menu-toggle" type="button" aria-controls="client-sidebar-navigation" aria-expanded={expanded}
          aria-label={t(expanded ? 'Close navigation' : 'Open navigation')} onClick={() => setExpanded((value) => !value)}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
            {expanded ? <path d="m6 6 12 12M6 18 18 6" /> : <path d="M4 6h16M4 12h16M4 18h16" />}
          </svg>
        </button>
      </div>

      <div className="client-sidebar-body" id="client-sidebar-navigation">
        <div className="client-sidebar-links">
          <nav className="client-nav-group" aria-label={t('Workspace navigation')}>
            {navLink(paths.clientHome, 'Dashboard', 'chart', true)}
            {navLink(paths.clientProjects, 'Projects', 'folder', true)}
          </nav>

          <section className="client-project-shortcuts">
            <button className="client-project-toggle" type="button" aria-expanded={projectExpanded}
              aria-controls="client-project-shortcuts" onClick={() => setProjectExpanded((value) => !value)}>
              <span>{t('Project navigation')}</span>
              <Icon name="chevron" className="client-project-chevron" />
            </button>
            <div id="client-project-shortcuts" hidden={!projectExpanded}>
              {portal.isPending && <p className="client-sidebar-hint" role="status">{t('Loading projects…')}</p>}
              {portal.isError && <p className="client-sidebar-hint" role="alert">{t('Projects could not be loaded.')} <button type="button" onClick={() => void portal.refetch()}>{t('Retry')}</button></p>}
              {projects.length > 0 ? (
                <>
                  <select className="client-project-select" aria-label={t('Choose a project')} value={selected?.id ?? ''}
                    onChange={(event) => { setLastProject(event.target.value); navigate(paths.clientProject(event.target.value)); }}>
                    {!selected && <option value="" disabled>{t('Choose a project')}</option>}
                    {projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
                  </select>
                  {selected && <nav className="client-nav-group" aria-label={t('Project navigation')}>
                    {navLink(paths.clientProject(selected.id), 'Overview', 'layers', true)}
                    {navLink(paths.clientMilestones(selected.id), 'Milestones', 'flag')}
                    {navLink(paths.clientReports(selected.id), 'Reports', 'file')}
                    {navLink(paths.clientDataCenter(selected.id), 'Documents & chat', 'mail')}
                    {navLink(paths.clientChangeRequests(selected.id), 'Change Requests', 'activity')}
                    {navLink(paths.clientContacts(selected.id), 'Contacts', 'phone')}
                  </nav>}
                </>
              ) : !portal.isPending && !portal.isError && <p className="client-sidebar-hint">{t('No projects yet')}</p>}
            </div>
          </section>
        </div>

        <div className="client-sidebar-footer">
          <nav className="client-nav-group" aria-label={t('Account navigation')}>
            {navLink(paths.clientProfile, 'Account settings', 'briefcase', true)}
          </nav>
          {logoutError && <p className="client-logout-error" role="alert">{logoutError}</p>}
          <button className="client-logout" type="button" disabled={leaving} onClick={() => void logout()}>
            <svg className="client-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M9 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h4M14 8l4 4-4 4M8 12h12" />
            </svg>
            {t(leaving ? 'Signing out…' : 'Log out')}
          </button>
        </div>
      </div>
    </aside>
  );
}
