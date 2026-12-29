import { TopbarCrumbs } from '@/layouts/TopbarCrumbs';
import { RoleSidebar } from '@/layouts/RoleSidebar';
import { Outlet } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { Notifications } from '@/features/client/Notifications';
import { initials } from './AdminUi';
import './admin.css';

/** Admin console shell (borek-flow-html): navy sidebar, white top bar with notifications and the signed-in user. */
export function AdminLayout() {
  const { user } = useAuth();
  if (!user) return null;

  return (
    <div className="bf-app role-sidebar-shell">
      <RoleSidebar />

      <div className="bf-main">
        <header className="bf-top">
          <TopbarCrumbs />
          <div className="bf-right">
            <Notifications />
            <span className="bf-who">
              <span className="bf-av" aria-hidden="true">{initials(user.name)}</span>
              {user.name}
            </span>
          </div>
        </header>
        <Outlet />
      </div>
    </div>
  );
}
