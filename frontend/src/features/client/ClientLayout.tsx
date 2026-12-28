import { Outlet, useLocation } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ClientSidebar } from './ClientSidebar';
import { Notifications } from './Notifications';
import { UserMenu } from './UserMenu';
import { Toast } from '@/features/accountManager/AccountManagerLayout';
import '@/features/accountManager/am.css';
import './clientPortal.css';
import './slateRounded.css';
import './clientSidebar.css';

/** The design titles every project tab "Client Portal", except Overview and a single report. */
/** The dashboard and the lists its number cards open. */
const LISTS: string[] = [paths.clientHome, paths.clientAwaitingInput, paths.clientAllMilestones, paths.clientAllReports];

function titleFor(pathname: string) {
  if (LISTS.includes(pathname)) return 'Dashboard';
  if (pathname.startsWith(paths.clientProfile)) return 'Profile';
  if (pathname === paths.clientProjects) return 'Projects';
  if (/^\/client\/projects\/[^/]+\/?$/.test(pathname)) return 'Overview';
  if (/^\/client\/projects\/[^/]+\/reports\/[^/]+\/?$/.test(pathname)) return 'Report details';
  if (/^\/client\/projects\/[^/]+\/data-management-center\/?$/.test(pathname)) return 'Data Management Center';
  if (/^\/client\/projects\/[^/]+\/milestones\/?$/.test(pathname)) return 'Milestones';
  if (/^\/client\/projects\/[^/]+\/reports\/?$/.test(pathname)) return 'Reports';
  if (/^\/client\/projects\/[^/]+\/change-requests\/?$/.test(pathname)) return 'Change Requests';
  if (/^\/client\/projects\/[^/]+\/contacts\/?$/.test(pathname)) return 'Contacts';
  return 'Client Portal';
}

/** Client portal. Uses the same shell (sidebar, top bar, theme and language switches) as the staff app. */
export function ClientLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const { t } = usePrefs();
  if (!user) return null;

  return (
    <div className="am am-slate am-client client-workspace">
      <div className="shell">
        <ClientSidebar />
        <div className="main">
          <header className="topbar">
            <h2>{t(titleFor(pathname))}</h2>
            <div className="right">
              <span className="cp cp-tools">
                <Notifications />
              </span>
              <UserMenu />
            </div>
          </header>
          <main className="content">
            <div className="fit cp">
              <Toast><Outlet /></Toast>
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
