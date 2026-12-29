import { TopbarCrumbs } from '@/layouts/TopbarCrumbs';
import { RoleSidebar } from '@/layouts/RoleSidebar';
import { Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { UserBadge } from '@/features/client/UserBadge';
import { Notifications } from '@/features/client/Notifications';
import { TaskPopup } from '@/features/tasks/TaskPopup';
import { Toast } from '@/features/accountManager/AccountManagerLayout';
import '@/features/accountManager/am.css';
import '@/features/client/clientPortal.css';
import '@/features/client/slateRounded.css';

/** Manager shell (borek_screens.html): sidebar, top bar with bell and the signed-in user. */
export function ManagerLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  if (!user) return null;
  // Task pages and a project's tabs are the PM screens: they keep their own styles, outside the portal's `.cp` scope.
  const pmScreen = /^\/manager\/(tasks\/|projects\/(?!new\b)(?![^/]+\/change-requests\/))/.test(pathname);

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
