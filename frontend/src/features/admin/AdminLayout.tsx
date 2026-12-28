import { TopbarCrumbs } from '@/layouts/TopbarCrumbs';
import { RoleSidebar } from '@/layouts/RoleSidebar';
import { Outlet } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { initials, usePopover } from './AdminUi';
import './admin.css';

/** Admin console shell (borek-flow-html): navy sidebar, white top bar with notifications and the signed-in user. */
export function AdminLayout() {
  const { user } = useAuth();
  const { t } = usePrefs();
  const bell = usePopover();
  if (!user) return null;

  return (
    <div className="bf-app role-sidebar-shell">
      <RoleSidebar />

      <div className="bf-main">
        <header className="bf-top">
          <TopbarCrumbs />
          <div className="bf-right">
            <div className="bf-anchor" ref={bell.ref}>
              <button type="button" className="bf-bell" aria-label={t('Notifications')} aria-haspopup="menu" aria-expanded={bell.open} onClick={() => bell.setOpen((o) => !o)}>
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" strokeWidth="1.6"><path d="M6 9a6 6 0 0 1 12 0c0 6 2 7 2 8H4c0-1 2-2 2-8M10 21h4" /></svg>
              </button>
              {bell.open && (
                <div className="bf-menu bf-notif" role="region" aria-label={t('Notifications')}>
                  <h3>{t('Notifications')}</h3>
                  <div className="bf-notif-sub">
                    <span aria-live="polite">{t('{n} unread', { n: 0 })}</span>
                    <button type="button" disabled>{t('Mark all as read')}</button>
                  </div>
                  <p className="bf-notif-empty">{t('You’re all caught up')}</p>
                </div>
              )}
            </div>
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
