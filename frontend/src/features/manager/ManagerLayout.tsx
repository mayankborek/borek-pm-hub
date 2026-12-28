import { RoleSidebar } from '@/layouts/RoleSidebar';
import { Outlet, useLocation } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { UserMenu } from '@/features/client/UserMenu';
import { Notifications } from '@/features/client/Notifications';
import { Toast } from '@/features/accountManager/AccountManagerLayout';
import { DashboardTabs, MANAGER_TABS, isDashboardPage } from '@/features/dashboard/DashboardTabs';
import '@/features/accountManager/am.css';
import '@/features/client/clientPortal.css';
import '@/features/client/slateRounded.css';

/** Top bar title per screen (borek_screens.html): the project tabs are titled by their section. */
function titleFor(pathname: string) {
  if (isDashboardPage(MANAGER_TABS, pathname)) return 'Dashboard';
  if (pathname.startsWith(paths.managerProfile)) return 'Profile';
  if (pathname === paths.managerTeam) return 'Team';
  if (pathname.startsWith(`${paths.managerPortfolioHealth}/`)) return 'Project Health';
  if (pathname.startsWith(paths.managerPreProjects)) return 'Pre-Projects';
  if (/^\/manager\/projects\/[^/]+\/offer\/?$/.test(pathname)) return 'Project Offer';
  if (pathname === paths.managerMyTasks) return 'My tasks';
  if (/^\/manager\/projects\/[^/]+\/?$/.test(pathname)) return 'Overview';
  if (/^\/manager\/projects\/[^/]+\/(status-)?reports\/[^/]+\/?$/.test(pathname)) return 'Report details';
  if (/^\/manager\/projects\/[^/]+\/reports\/?$/.test(pathname)) return 'Reports';
  if (/^\/manager\/projects\/[^/]+\/data-management-center\/?$/.test(pathname)) return 'Data Management Center';
  if (/^\/manager\/projects\/[^/]+\/stakeholders\/?$/.test(pathname)) return 'Stakeholders';
  if (/^\/manager\/projects\/[^/]+\/board\/?$/.test(pathname)) return 'Board';
  if (/^\/manager\/projects\/[^/]+\/list\/?$/.test(pathname)) return 'Backlog';
  if (pathname === paths.managerTaskNew) return 'Create task';
  if (pathname.startsWith('/manager/tasks/')) return 'Task details';
  if (/^\/manager\/projects\/[^/]+\/change-requests(\/[^/]+)?\/?$/.test(pathname)) return 'Change Requests';
  return 'Projects';
}

/** Manager shell (borek_screens.html): sidebar (Dashboard, Pre-Projects, Team; Projects, Project Health and Change Requests are Dashboard tabs), titled top bar with bell and the signed-in user. */
export function ManagerLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const { t } = usePrefs();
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
            <h2>{t(titleFor(pathname))}</h2>
            <div className="right">
              <span className="cp cp-tools">
                <Notifications />
              </span>
              <UserMenu profilePath={paths.managerProfile} />
            </div>
          </header>
          <main className="content">
            <DashboardTabs tabs={MANAGER_TABS} />
            <div className={pmScreen ? 'fit' : 'fit cp'}>
              <Toast><Outlet /></Toast>
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
