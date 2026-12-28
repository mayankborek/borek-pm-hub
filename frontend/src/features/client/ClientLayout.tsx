import { TopbarCrumbs } from '@/layouts/TopbarCrumbs';
import { Outlet } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { ClientSidebar } from './ClientSidebar';
import { Notifications } from './Notifications';
import { UserBadge } from './UserBadge';
import { Toast } from '@/features/accountManager/AccountManagerLayout';
import '@/features/accountManager/am.css';
import './clientPortal.css';
import './slateRounded.css';
import './clientSidebar.css';

/** Client portal. Uses the same shell (sidebar, top bar, theme and language switches) as the staff app. */
export function ClientLayout() {
  const { user } = useAuth();
  if (!user) return null;

  return (
    <div className="am am-slate am-client client-workspace">
      <div className="shell">
        <ClientSidebar />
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
            <div className="fit cp">
              <Toast><Outlet /></Toast>
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
