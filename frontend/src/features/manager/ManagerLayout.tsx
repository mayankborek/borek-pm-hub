import { TopbarCrumbs } from '@/layouts/TopbarCrumbs';
import { RoleSidebar } from '@/layouts/RoleSidebar';
import { Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { UserBadge } from '@/features/client/UserBadge';
import { Notifications } from '@/features/client/Notifications';
import { TaskPopup } from '@/features/tasks/TaskPopup';
import { Toast } from '@/features/accountManager/AccountManagerLayout';
import { DashboardTabs, MANAGER_TABS } from '@/features/dashboard/DashboardTabs';
import '@/features/accountManager/am.css';
import '@/features/client/clientPortal.css';
import '@/features/client/slateRounded.css';

/** Manager shell (borek_screens.html): sidebar (Dashboard, Pre-Projects, Team; Projects, Project Health and Change Requests are Dashboard tabs), top bar with bell and the signed-in user. */
export function ManagerLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  if (!user) return null;
  // Everything but the other entries and the account pages is reached from the Dashboard tabs.
  // Task pages, Backlog, Board and Reports are the PM screens: they keep their own styles, outside the portal's `.cp` scope.
  const pmScreen = /^\/manager\/(tasks\/|projects\/[^/]+\/(list|board|reports))/.test(pathname);

  return (
    <div className="am am-slate am-client role-sidebar-shell">
      <div className="shell">
        <RoleSidebar />
        <div className="main">
          <header className="topbar">
            <TopbarCrumbs />
            <div className="right">
              <span className="cp cp-tools">
                <Notifications />
              </span>
              <UserBadge />
            </div>
          </header>
          <main className="content">
            <DashboardTabs tabs={MANAGER_TABS} />
            <div className={pmScreen ? 'fit' : 'fit cp'}>
              <Toast><Outlet /></Toast>
            </div>
          </main>
        </div>
        {/* A PM screen, so it needs the PM style scope (see ManagerPmScope). */}
        <div className="shell pm mgr-pm" style={{ display: 'contents' }}>
          <TaskPopup />
        </div>
      </div>
    </div>
  );
}
