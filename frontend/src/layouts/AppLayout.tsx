import { paths } from '@/app/routes';
import { TopbarCrumbs } from '@/layouts/TopbarCrumbs';
import { RoleSidebar } from '@/layouts/RoleSidebar';
import { Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { Notifications } from '@/features/client/Notifications';
import { UserBadge } from '@/features/client/UserBadge';
import { TaskPopup } from '@/features/tasks/TaskPopup';
import '@/features/client/clientPortal.css';
import './pmShell.css';

/** The PM's dashboard pages and the lists behind its number cards. */
const DASHBOARD_PAGES: string[] = [paths.dashboard, paths.projects, paths.portfolioHealth, paths.allChangeRequests, paths.blockedTasks, paths.overdueTasks];

export function AppLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  if (!user) return null;

  // The Dashboard, Projects, Project Health and Change Requests share the same page edges.
  const dashPage = user.role === 'pm' && (DASHBOARD_PAGES.includes(pathname.replace(/\/+$/, '')) || pathname.startsWith(paths.preProjects));

  return (
    <div className="shell pm role-sidebar-shell">
      <RoleSidebar />

      <div className="main">
        <header className="topbar">
          <div className="topbar-row">
            <TopbarCrumbs />
            <div className="topbar-actions">
              <Notifications />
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
