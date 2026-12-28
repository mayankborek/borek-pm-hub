import { paths } from '@/app/routes';
import { TopbarCrumbs } from '@/layouts/TopbarCrumbs';
import { PM_TABS, isDashboardPage } from '@/features/dashboard/DashboardTabs';
import { RoleSidebar } from '@/layouts/RoleSidebar';
import { Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { Notifications } from '@/features/client/Notifications';
import { UserBadge } from '@/features/client/UserBadge';
import { TaskPopup } from '@/features/tasks/TaskPopup';
import '@/features/client/clientPortal.css';
import './pmShell.css';

export function AppLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  if (!user) return null;

  // The Dashboard, Projects, Project Health and Change Requests share the same page edges.
  const dashPage = user.role === 'pm' && (isDashboardPage(PM_TABS, pathname) || pathname.startsWith(paths.preProjects));

  return (
    <div className="shell pm role-sidebar-shell">
      <RoleSidebar />

      <div className="main">
        <header className="topbar">
          <div className="topbar-row">
            <TopbarCrumbs />
            <div className="topbar-actions">
              <Notifications />
              <span className="topbar-divider" aria-hidden="true" />
              <UserBadge />
            </div>
          </div>
        </header>
        <main className={dashPage ? 'content dash-page' : 'content'}>
          <div className="fit">
            <Outlet />
          </div>
        </main>
      </div>
      <TaskPopup />
    </div>
  );
}
