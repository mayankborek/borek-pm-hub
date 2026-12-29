import { TopbarCrumbs } from '@/layouts/TopbarCrumbs';
import { RoleSidebar } from '@/layouts/RoleSidebar';
import { Outlet } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { initials } from '@/features/admin/AdminUi';
import { Notifications } from '@/features/client/Notifications';
import { TaskPopup } from '@/features/tasks/TaskPopup';
import '@/features/admin/admin.css';
import './developer.css';

/** Developer shell (borek-flow-screens): navy sidebar, white top bar with bell and the signed-in user. */
export function DeveloperLayout() {
  const { user } = useAuth();
  if (!user) return null;

  return (
    <div className="bf-app dv-app role-sidebar-shell">
      <RoleSidebar />

      <div className="bf-main dv-main">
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
        <main className="dv-content">
          <Outlet />
        </main>
      </div>
      <TaskPopup />
    </div>
  );
}
