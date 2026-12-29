import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState } from '@/shared/ui/States';
import '@/features/portfolioHealth/portfolioHealth.css';
import './dashboardTabs.css';

export interface CountedRow {
  key: string;
  cells: ReactNode[];
}

/** The list behind a number card on a dashboard: a way back, the title with the same count, and one row per item. */
export function CountedList({ back, title, note, count, columns, rows, empty, filter, footer }: {
  back: string;
  title: string;
  note?: string;
  count: number;
  columns: string[];
  rows: CountedRow[];
  empty: string;
  /** The filter dropdown above the table. */
  filter?: ReactNode;
  footer?: ReactNode;
}) {
  const { t } = usePrefs();
  return (
    <div className="ph">
      <div><Link className="all-projects" style={{ marginBottom: 0 }} to={back}>← {t('Back to Dashboard')}</Link></div>
      <section className="ph-card" aria-label={t(title)}>
        <h2>{t(title)} · {count}</h2>
        <p className="ph-card-sub">{note}</p>
        {filter}
        {rows.length === 0 ? (
          <EmptyState title={empty} />
        ) : (
          <table className="ph-table">
            <thead><tr>{columns.map((c) => <th key={c}>{t(c)}</th>)}</tr></thead>
            <tbody>
              {rows.map((r) => <tr key={r.key}>{r.cells.map((cell, i) => <td key={columns[i]}>{cell}</td>)}</tr>)}
            </tbody>
          </table>
        )}
        {footer}
      </section>
    </div>
  );
}
