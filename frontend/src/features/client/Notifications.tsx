import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { useInPlaceLink } from '@/features/tasks/taskLink';
import { Avatar } from '@/features/tasks/TaskParts';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { BellIcon } from '@/shared/ui/BellBadge';
import { useNotificationFeed } from './notificationsApi';
import type { ClientNotification } from './types';
import './notifications.css';

const Bell = ({ size = 20 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M6 9a6 6 0 0 1 12 0c0 6 2 7 2 8H4c0-1 2-2 2-8M10 21h4" />
  </svg>
);

/** The gap to the screen edge on a phone. */
const EDGE = 12;

/** Bell button with the notifications popup, for every role (closes on outside click, Escape or choosing an item). */
export function Notifications() {
  const { t } = usePrefs();
  const inPlace = useInPlaceLink();
  const user = useAuth().user;
  const role = user?.role;
  // Admins get no project notifications.
  const feed = useNotificationFeed(role === 'admin' ? undefined : role, user?.id);
  const [open, setOpen] = useState(false);
  const [shift, setShift] = useState(0);
  const wrap = useRef<HTMLSpanElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const place = () => {
      if (wrap.current) setShift(wrap.current.getBoundingClientRect().right - document.documentElement.clientWidth + EDGE);
    };
    const onDown = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        button.current?.focus();
      }
    };
    place();
    window.addEventListener('resize', place);
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('resize', place);
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const { items, unread } = feed;

  return (
    <span ref={wrap} className="nt">
      <button
        ref={button}
        type="button"
        className="nt-bell"
        aria-label={unread ? t('Notifications ({n} unread)', { n: unread }) : t('Notifications')}
        aria-expanded={open}
        aria-controls="notifications"
        onClick={() => setOpen((v) => !v)}
      >
        <BellIcon unread={unread}><Bell /></BellIcon>
      </button>
      {open && (
        <div className="nt-panel" id="notifications" role="region" aria-label={t('Notifications')} style={{ '--nt-shift': `${shift}px` } as CSSProperties}>
          <div className="nt-head">
            <h2>{t('Notifications')}</h2>
            {unread > 0 && (
              <>
                <span className="nt-count">{t('{n} unread', { n: unread })}</span>
                <button type="button" onClick={feed.markAllRead}>{t('Mark all as read')}</button>
              </>
            )}
          </div>
          {items.length === 0 ? (
            <p className="nt-empty">{t(feed.loading ? 'Loading…' : feed.failed ? 'Something went wrong. Please try again.' : 'No notifications yet.')}</p>
          ) : (
            <ul>
              {items.map((n) => (
                <li key={n.id}>
                  <Link
                    className={n.unread ? 'nt-item is-new' : 'nt-item'}
                    {...inPlace(n.to)}
                    onClick={() => {
                      if (n.unread) feed.markRead(n.id);
                      feed.refreshScreens();
                      setOpen(false);
                    }}
                  >
                    {n.actor ? <Avatar user={n.actor} round /> : <span className="avatar nt-system" aria-hidden="true"><Bell size={16} /></span>}
                    <span className="nt-text">
                      <Headline item={n} />
                      <span className="nt-meta">{n.meta}</span>
                    </span>
                    {n.unread && <span className="nt-dot" role="img" aria-label={t('Unread')} />}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </span>
  );
}

/** What happened, with the person who did it in bold when the sentence starts with them. */
function Headline({ item }: { item: ClientNotification }) {
  const { t } = usePrefs();
  const text = t(item.headline);
  const who = item.actor?.name;
  return (
    <span className="nt-line" title={text}>
      {who && text.startsWith(who) ? <><b>{who}</b>{text.slice(who.length)}</> : text}
    </span>
  );
}
