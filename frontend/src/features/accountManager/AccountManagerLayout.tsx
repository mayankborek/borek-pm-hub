import { TopbarCrumbs } from '@/layouts/TopbarCrumbs';
import { RoleSidebar } from '@/layouts/RoleSidebar';
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { Outlet } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { UserBadge } from '@/features/client/UserBadge';
import { Notifications } from '@/features/client/Notifications';
import './am.css';
import '@/features/client/clientPortal.css';
import '@/features/client/slateRounded.css';

const SayContext = createContext<(message: string) => void>(() => undefined);
/** Shows a short toast, as the design does for actions that have no backend yet. */
export const useSay = () => useContext(SayContext);

export function Toast({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState('');
  const [shown, setShown] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const say = useCallback((m: string) => {
    setMessage(m);
    setShown(true);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setShown(false), 1800);
  }, []);
  return (
    <SayContext.Provider value={say}>
      {children}
      <div className={shown ? 'toast show' : 'toast'} role="status">{message}</div>
    </SayContext.Provider>
  );
}

/** Account Manager shell (design.html): sidebar, top bar with bell and profile. */
export function AccountManagerLayout() {
  const { user } = useAuth();
  if (!user) return null;

  return (
    <div className="am am-slate am-client role-sidebar-shell">
      <Toast>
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
              <div className="fit">
                <Outlet />
              </div>
            </main>
          </div>
        </div>
      </Toast>
    </div>
  );
}
