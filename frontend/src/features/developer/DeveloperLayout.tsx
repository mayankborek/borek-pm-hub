import { TopbarCrumbs } from '@/layouts/TopbarCrumbs';
import { RoleSidebar } from '@/layouts/RoleSidebar';
import { Link, Outlet } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useInPlaceLink } from '@/features/tasks/taskLink';
import { initials, usePopover } from '@/features/admin/AdminUi';
import { BellIcon } from '@/shared/ui/BellBadge';
import { TaskPopup } from '@/features/tasks/TaskPopup';
import { useDevNotifications } from './devNotifications';
import '@/features/admin/admin.css';
import './developer.css';

const Bell = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" strokeWidth="1.6"><path d="M6 9a6 6 0 0 1 12 0c0 6 2 7 2 8H4c0-1 2-2 2-8M10 21h4" /></svg>
);

/** Notifications popover (borek-flow-screens "Overlays"): unread count, Mark all as read, one row per event. */
function NotificationsMenu() {
  const inPlace = useInPlaceLink();
  const { t } = usePrefs();
  const bell = usePopover();
  const feed = useDevNotifications();
  return (
    <div className="bf-anchor" ref={bell.ref}>
      <button
        type="button"
        className="bf-bell"
        aria-label={feed.unread ? t('Notifications ({n} unread)', { n: feed.unread }) : t('Notifications')}
        aria-haspopup="true"
        aria-expanded={bell.open}
        onClick={() => bell.setOpen((o) => !o)}
      >
        <BellIcon unread={feed.unread}><Bell /></BellIcon>
      </button>
      {bell.open && (
        <div className="dv-notif" role="region" aria-label={t('Notifications')}>
          <h2>{t('Notifications')}</h2>
          <div className="dv-notif-sub">
            <span>{t('{n} unread', { n: feed.unread })}</span>
            <button type="button" disabled={!feed.unread} onClick={feed.markAllRead}>{t('Mark all as read')}</button>
          </div>
          {feed.items.length === 0 ? (
            <p className="dv-notif-empty">{t('You’re all caught up')}</p>
          ) : (
            <ul>
              {feed.items.map((n) => (
                <li key={n.id}>
                  <Link
                    {...inPlace(n.to)}
                    onClick={() => {
                      if (n.unread) feed.markRead(n.id);
                      bell.setOpen(false);
                    }}
                  >
                    <span className="dv-notif-av" aria-hidden="true">{initials(n.actor || 'BF')}</span>
                    <span className="dv-notif-body">
                      <span>{n.headline}</span>
                      <small>{n.meta}</small>
                    </span>
                    {n.unread && <i className="dv-notif-dot" aria-label={t('Unread')} />}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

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
            <NotificationsMenu />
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
