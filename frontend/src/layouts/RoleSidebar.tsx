import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { homeFor, paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { useMyPermissions, usePreProjectsTab } from '@/features/auth/permissionsApi';
import type { Page, Project } from '@/features/projects/types';
import { Icon, type IconName } from '@/features/client/icons';
import { api, describeApiError } from '@/shared/api/client';
import { useWaitingOffers } from '@/features/preProjects/preProjectsApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import logo from '@/assets/borek-solutions-nav-white.svg';
import '@/features/client/clientSidebar.css';
import './roleSidebar.css';

type Item = { to: string; label: string; icon: IconName; end?: boolean; count?: number };
const item = (to: string, label: string, icon: IconName, end = false): Item => ({ to, label, icon, end });

/** Shared sidebar chrome; each role links only to its own existing route family. */
export function RoleSidebar() {
  const { user, signOut } = useAuth();
  const { t } = usePrefs();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const permissions = useMyPermissions().data;
  const preProjects = usePreProjectsTab();
  const waiting = useWaitingOffers().data;
  const [expanded, setExpanded] = useState(false);
  const [projectNavOpen, setProjectNavOpen] = useState(true);
  const [lastProject, setLastProject] = useState('');
  const [leaving, setLeaving] = useState(false);
  const [error, setError] = useState('');
  const role = user?.role;
  const routeProject = pathname.match(/^\/(?:manager\/|account-manager\/)?projects\/([^/]+)/)?.[1];
  const projects = useQuery({
    queryKey: ['sidebar-projects', user?.id], enabled: !!user && role !== 'admin',
    queryFn: async () => {
      const all: Project[] = [];
      for (let page = 1; ; page++) {
        const result = await api<Page<Project>>(`/projects?page_size=200&page=${page}`);
        all.push(...result.items);
        if (!result.items.length || all.length >= result.total) return all;
      }
    },
  });
  const selected = projects.data?.find((p) => p.id === (routeProject ?? lastProject)) ?? (!routeProject ? projects.data?.[0] : undefined);
  const detail = useQuery({
    queryKey: ['projects', 'detail', selected?.id], enabled: role === 'pm' && !!selected,
    queryFn: () => api<Project>(`/projects/${selected!.id}`),
  });
  useEffect(() => { setExpanded(false); }, [pathname]);
  useEffect(() => { if (routeProject) setProjectNavOpen(true); }, [routeProject]);
  useEffect(() => { if (selected) setLastProject(selected.id); }, [selected?.id]);
  if (!user || role === 'client') return null;

  const pm = role === 'pm';
  const manager = role === 'manager';
  const am = role === 'account_manager';
  const admin = role === 'admin';
  const profile = admin ? paths.adminProfile : manager ? paths.managerProfile : am ? paths.amProfile : paths.profile;
  const projectPath = manager ? paths.managerProject : am ? paths.amProject : paths.project;
  const links: Item[] = admin ? [
    item(paths.adminUsers, 'Users', 'briefcase'), item(paths.adminOrganisations, 'Client organisations', 'folder'),
    item(paths.adminAccess, 'Access', 'check'), item(paths.adminPreProjects, 'Pre-Projects', 'layers'),
  ] : [
    item(homeFor(user.role), 'Overview', 'chart', true),
    ...(role !== 'developer' ? [item(manager ? paths.managerProjects : am ? paths.amProjects : paths.projects, 'Projects', 'folder')] : []),
    ...(manager && (permissions?.team_capacity || permissions?.team_workload) ? [item(paths.managerTeam, 'Team', 'briefcase')] : []),
    ...(manager && permissions?.my_tasks ? [item(paths.managerMyTasks, 'My tasks', 'check')] : []),
    ...(am && permissions?.my_tasks ? [item(paths.amTasks, 'Task List', 'check')] : []),
    ...(role !== 'developer' ? [item(manager ? paths.managerPortfolioHealth : am ? paths.amPortfolioHealth : paths.portfolioHealth, 'All Projects Status', 'activity')] : []),
    ...(pm ? [item(paths.allChangeRequests, 'Change Requests', 'activity')] : manager || am ? [item(manager ? paths.managerAllChangeRequests : paths.amAllChangeRequests, 'Change Requests', 'activity')] : []),
    ...(preProjects ? [{ ...item(manager ? paths.managerPreProjects : am ? paths.amPreProjects : paths.preProjects, 'Pre-Projects', 'layers'), count: pm ? waiting : 0 }] : []),
  ];
  const projectLinks: Item[] = [];
  if (selected) {
    const id = selected.id;
    projectLinks.push(item(projectPath(id), 'Overview', 'overview', true));
    if (!am) projectLinks.push(item(manager ? paths.managerBoard(id) : paths.projectBoard(id), 'Board', 'board'), item(manager ? paths.managerBacklog(id) : paths.projectList(id), 'Backlog', 'list'));
    const lead = pm && detail.data?.members?.some((member) => member.user_id === user.id && member.project_role === 'project_lead');
    if (lead) projectLinks.push(item(paths.projectChangeRequests(id), 'Change Requests', 'activity'), item(paths.projectMilestones(id), 'Milestones', 'flag'));
    if (lead || manager || am) {
      projectLinks.push(item(manager ? paths.managerReports(id) : am ? paths.amReports(id) : paths.projectReports(id), 'Reports', 'file'));
      if (selected.type === 'external') projectLinks.push(item(manager ? paths.managerDataCenter(id) : am ? paths.amDataCenter(id) : paths.projectDataCenter(id), 'Documents & chat', 'mail'));
      if (!am || selected.type === 'external') projectLinks.push(item(manager ? paths.managerOffer(id) : am ? paths.amOffer(id) : paths.projectOffer(id), 'Project Offer', 'file'));
      if (manager || am) projectLinks.push(item(manager ? paths.managerStakeholders(id) : paths.amStakeholders(id), 'Stakeholders', 'briefcase'));
      if (lead) projectLinks.push(item(paths.projectSettings(id), 'Settings', 'settings'));
    }
  }
  // Developers have no Projects item: the project list is part of their Dashboard and keeps that item highlighted.
  const onProjects = (link: Item) => role === 'developer' && link.label === 'Overview' && pathname === paths.projects;
  const renderLink = (link: Item) => <NavLink key={link.to} to={link.to} end={link.end} onClick={() => setExpanded(false)} className={({ isActive }) => `client-nav-link${isActive || onProjects(link) ? ' is-active' : ''}`}><Icon name={link.icon} className="client-nav-icon" /><span>{t(link.label)}</span>{!!link.count && <span className="client-nav-count" role="img" aria-label={t(link.count === 1 ? '1 offer waiting for you' : '{n} offers waiting for you', { n: link.count })}>{link.count > 99 ? '99+' : link.count}</span>}</NavLink>;
  const logout = async () => {
    if (leaving) return;
    setLeaving(true); setError('');
    try { await signOut(); navigate(paths.login, { replace: true }); }
    catch (err) { setError(describeApiError(err, t('Could not sign out. Please try again.'))); setLeaving(false); }
  };
  return (
    <aside className={`client-sidebar${expanded ? ' is-expanded' : ''}`} aria-label={t('Main')}>
      <div className="client-sidebar-head">
        <Link className="client-sidebar-brand" to={homeFor(user.role)} aria-label={t('Borek Flow home')} onClick={() => setExpanded(false)}><img className="logo" src={logo} alt="Borek Solutions Group" /></Link>
        <button className="client-menu-toggle" type="button" aria-controls="role-sidebar-navigation" aria-expanded={expanded} aria-label={t(expanded ? 'Close navigation' : 'Open navigation')} onClick={() => setExpanded((value) => !value)}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">{expanded ? <path d="m6 6 12 12M6 18 18 6" /> : <path d="M4 6h16M4 12h16M4 18h16" />}</svg>
        </button>
      </div>
      <div className="client-sidebar-body" id="role-sidebar-navigation">
        <div className="client-sidebar-links">
          <nav className="client-nav-group" aria-label={t('Workspace navigation')}>{links.map(renderLink)}</nav>
          {role === 'developer' && <section className="client-project-shortcuts">
            <div>
              {projects.isPending && <p className="client-sidebar-hint" role="status">{t('Loading projects…')}</p>}
              {projects.isError && <p className="client-sidebar-hint" role="alert">{t('Projects could not be loaded.')} <button type="button" onClick={() => void projects.refetch()}>{t('Retry')}</button></p>}
              {!!projects.data?.length && <select className="client-project-select" aria-label={t('Choose a project')} value={selected?.id ?? ''} onChange={(event) => { setLastProject(event.target.value); navigate(projectPath(event.target.value)); }}>
                {!selected && <option value="" disabled>{t('Choose a project')}</option>}{projects.data.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>}
              {selected && <div className="client-project-nav">
                <button className="client-project-nav-toggle" type="button" aria-expanded={projectNavOpen} onClick={() => setProjectNavOpen((open) => !open)}>
                  <span className="client-project-nav-title"><span className="client-project-nav-dot" aria-hidden="true" />{selected.name}</span>
                  <span className="client-project-nav-chevron" aria-hidden="true">{projectNavOpen ? '⌃' : '⌄'}</span>
                </button>
                {projectNavOpen && <nav className="client-nav-group" aria-label={t('Project navigation')}>{projectLinks.map(renderLink)}</nav>}
              </div>}
              {projects.data?.length === 0 && <p className="client-sidebar-hint">{t('No projects yet')}</p>}
            </div>
          </section>}
        </div>
        <div className="client-sidebar-footer">
          <nav className="client-nav-group" aria-label={t('Account navigation')}>{renderLink(item(profile, 'Account settings', 'settings'))}</nav>
          {error && <p className="client-logout-error" role="alert">{error}</p>}
          <button className="client-logout" type="button" disabled={leaving} onClick={() => void logout()}><svg className="client-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h4M14 8l4 4-4 4M8 12h12" /></svg>{t(leaving ? 'Signing out…' : 'Log out')}</button>
        </div>
      </div>
    </aside>
  );
}
