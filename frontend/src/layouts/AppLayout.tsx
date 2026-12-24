import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { navItems, paths } from '@/app/routes';
import { usePreProjectsTab } from '@/features/auth/permissionsApi';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import flowLogo from '@/assets/borek-flow-nav-white.svg';
import solutionsLogo from '@/assets/borek-solutions-nav-white.svg';
import { Notifications } from '@/features/client/Notifications';
import { UserMenu } from '@/features/client/UserMenu';
import '@/features/client/clientPortal.css';
import { DashboardTabs, PM_TABS, isDashboardPage } from '@/features/dashboard/DashboardTabs';
import { DevProjectsNav } from './DevProjectsNav';
import './pmShell.css';

export function AppLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const { t } = usePrefs();
  const preProjects = usePreProjectsTab();
  if (!user) return null;

  const title =
    pathname === paths.profile || pathname.startsWith(`${paths.profile}/`)
      ? 'Profile'
      : pathname === paths.myWork
        ? 'My Work'
        : pathname === paths.projectNew
          ? 'Create Project'
          : pathname === paths.projects && user.role === 'developer'
          ? 'My Projects'
          : user.role === 'pm' && isDashboardPage(PM_TABS, pathname)
          ? 'Dashboard'
          : pathname.startsWith(`${paths.portfolioHealth}/`)
          ? 'Project Health'
          : /^\/projects\/(?!new$)[^/]+\/board\/?$/.test(pathname)
        ? 'Board'
        : /^\/projects\/(?!new$)[^/]+\/list\/?$/.test(pathname)
        ? 'Backlog'
        : /^\/projects\/[^/]+\/milestones\/?$/.test(pathname)
        ? 'Milestones'
        : /^\/projects\/[^/]+\/offer\/?$/.test(pathname)
        ? 'Project Offer'
        : /^\/projects\/[^/]+\/settings(\/|$)/.test(pathname)
        ? 'Settings'
        : /^\/projects\/[^/]+\/change-requests\/?$/.test(pathname)
        ? 'Change Requests'
        : /^\/projects\/(?!new$)[^/]+\/?$/.test(pathname)
        ? 'Overview'
        : pathname.startsWith(`${paths.tasks}/`)
        ? 'Task details'
        : navItems.find((i) => pathname === i.to || pathname.startsWith(`${i.to}/`))?.label ?? 'Borek Flow';

  const items = navItems.filter((i) => i.roles.includes(user.role) && (i.to !== paths.preProjects || preProjects));

  // Projects, their tasks, Project Health and change requests are all reached from the Dashboard tabs.
  const underDashboard = [paths.projects, paths.tasks, paths.portfolioHealth, paths.allChangeRequests].some((p) => pathname === p || pathname.startsWith(`${p}/`));

  return (
    <div className="shell pm">
      <aside className="sidebar">
        <Link to={paths.dashboard} className="brand" aria-label="Borek Flow">
          <img src={flowLogo} alt="Borek Flow" width={130} height={35} />
        </Link>
        <nav aria-label={t('Main')}>
          {items.map((item) => (
            <NavLink key={item.to} to={item.to} className={({ isActive }) => (isActive || (item.to === paths.dashboard && underDashboard) ? 'nav-link active' : 'nav-link')}>
              {t(item.label)}
            </NavLink>
          ))}
          {user.role === 'developer' && <DevProjectsNav />}
        </nav>
        <img className="corp" src={solutionsLogo} alt="Borek Solutions Group" width={93} height={24} />
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="topbar-row">
            <h1 className="topbar-title">{t(title)}</h1>
            <div className="topbar-actions">
              <Notifications />
              <span className="topbar-divider" aria-hidden="true" />
              <UserMenu profilePath={paths.profile} />
            </div>
          </div>
        </header>
        <main className="content">
          <div className="fit">
            {user.role === 'pm' && <DashboardTabs tabs={PM_TABS} />}
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
