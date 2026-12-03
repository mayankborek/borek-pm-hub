import type { ReactNode } from 'react';
import './bellBadge.css';

/** The bell icon with a count badge that appears on it whenever something is unread. */
export function BellIcon({ unread, children }: { unread: number; children: ReactNode }) {
  return (
    <span className="bell-wrap">
      {children}
      {unread > 0 && (
        <span className="bell-badge" aria-hidden="true">
          {unread > 9 ? '9+' : unread}
        </span>
      )}
    </span>
  );
}
