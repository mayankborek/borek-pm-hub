import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { usePrefs } from '@/shared/prefs/PrefsContext';

/** A small list card beside the main column (client dashboard and project Overview). `all` is the page with the whole list. */
export function SideList({ id, title, empty, all, children }: { id: string; title: string; empty: string; all?: string; children: ReactNode[] }) {
  const { t } = usePrefs();
  return (
    <section className="workdesk-list pm-desk-next" aria-labelledby={id}>
      <div className="ch-side-head">
        <h3 id={id}>{t(title)}</h3>
        {all && children.length > 0 && <Link className="pm-desk-link" to={all}>{t('View all')}</Link>}
      </div>
      <ul>{children.length ? children : <li><span>{t(empty)}</span></li>}</ul>
    </section>
  );
}
