import { DashboardTabs, PM_TABS, isDashboardPage } from '@/features/dashboard/DashboardTabs';
import { RoleSidebar } from '@/layouts/RoleSidebar';
import { Outlet, useLocation } from 'react-router-dom';
import { navItems, paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Notifications } from '@/features/client/Notifications';
import { UserMenu } from '@/features/client/UserMenu';
import '@/features/client/clientPortal.css';
import './pmShell.css';

export function AppLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const { t } = usePrefs();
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
        : /^\/projects\/[^/]+\/data-management-center\/?$/.test(pathname)
        ? 'Data Management Center'
        : /^\/projects\/[^/]+\/settings(\/|$)/.test(pathname)
        ? 'Settings'
        : /^\/projects\/[^/]+\/change-requests\/?$/.test(pathname)
        ? 'Change Requests'
        : /^\/projects\/(?!new$)[^/]+\/?$/.test(pathname)
        ? 'Overview'
        : pathname.startsWith(`${paths.tasks}/`)
        ? 'Task details'
        : navItems.find((i) => pathname === i.to || pathname.startsWith(`${i.to}/`))?.label ?? 'Borek Flow';


  // Projects, their tasks, Project Health and change requests are all reached from the Dashboard tabs.

  return (
    <div className="shell pm role-sidebar-shell">
      <RoleSidebar />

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
