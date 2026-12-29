import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ListPager, usePaged } from '@/features/admin/AdminUi';
import { Icon } from '@/features/client/icons';
import type { MilestoneState } from '@/features/client/types';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { FilterSelect } from '@/shared/ui/FilterSelect';
import '@/features/tasks/myWork.css';
import './dashboard.css';
import './pmList.css';
import '@/features/accountManager/amDesk.css';

/** The list behind a number card on the Manager's and the client's dashboard. */

export interface PortfolioRow {
  id: string;
  /** Where the row leads; without it the row is not a link. */
  to?: string;
  name: string;
  /** Beside the project under the name. */
  note?: string;
  project: { id: string; name: string };
  /** The status filter's value and its label. */
  status: string;
  statusLabel: string;
  cells: ReactNode[];
}

/** The colour of a milestone's status; planned ones stay grey. */
export const MILESTONE_CHIP: Partial<Record<MilestoneState, string>> = { done: ' is-done', late: ' is-blocked', at_risk: ' is-warn', in_progress: ' is-in_progress', revised: ' is-in_progress' };

/** Search, project and status filters above a table in the shared list card. The first column is the row's name and project. */
export function PortfolioList({ title, projectPath, note, search, columns, rows, empty, noMatch, footer, extraFilter, statusFilter = ['Filter by status', 'All statuses'] }: {
  title: string;
  projectPath: (id: string) => string;
  note?: string;
  search: string;
  columns: string[];
  rows: PortfolioRow[];
  empty: string;
  noMatch: string;
  footer: string;
  /** A filter of the page itself, before the shared ones. It stays when there are no rows. */
  extraFilter?: ReactNode;
  /** The status filter's label and its "all" option. */
  statusFilter?: [string, string];
}) {
  const { t } = usePrefs();
  const [q, setQ] = useState('');
  const [project, setProject] = useState('');
  const [status, setStatus] = useState('');
  const needle = q.trim().toLowerCase();
  const found = rows.filter(
    (r) => (!project || r.project.id === project) && (!status || r.status === status) && (!needle || `${r.name} ${r.project.name}`.toLowerCase().includes(needle)),
  );
  const paged = usePaged(found);
  /** Any change to the filters goes back to the first page. */
  const change = (set: (value: string) => void) => (value: string) => {
    set(value);
    paged.setPage(1);
  };
  const clear = () => [setQ, setProject, setStatus].forEach((set) => change(set)(''));
  const projects = [...new Map(rows.map((r) => [r.project.id, r.project.name]))].sort((a, b) => a[1].localeCompare(b[1]));
  const statuses = [...new Map(rows.map((r) => [r.status, r.statusLabel]))];

  return (
    <section className="workdesk pm-desk pm-list am-desk am-table" aria-labelledby="portfolio-list-title">
      <header className="workdesk-heading">
        <h2 id="portfolio-list-title">{t(title)}</h2>
      </header>
      <div className="workdesk-list">
        {(rows.length > 0 || extraFilter) && (
          <div className="workdesk-controls">
            {note && <span className="workdesk-muted">{note}</span>}
            <div className="pm-list-tools">
              {rows.length > 0 && (
                <label className="workdesk-search">
                  <Icon name="search" />
                  <input type="search" value={q} onChange={(e) => change(setQ)(e.target.value)} placeholder={t(search)} aria-label={t(search)} />
                </label>
              )}
              {extraFilter}
              {rows.length > 0 && (
                <>
                <FilterSelect label="Filter by project" options={[['', 'All projects'], ...projects]} value={project} onChange={change(setProject)} />
                <FilterSelect
                  label={statusFilter[0]}
                  options={[['', statusFilter[1], rows.length], ...statuses.map(([key, label]) => [key, label, rows.filter((r) => r.status === key).length] as const)]}
                  value={status}
                  onChange={change(setStatus)}
                />
                </>
              )}
            </div>
          </div>
        )}
        {!found.length ? (
          <div className="workdesk-empty">
            <h3>{t(rows.length ? noMatch : empty)}</h3>
            {rows.length > 0 && <button type="button" onClick={clear}>{t('Clear filters')}</button>}
          </div>
        ) : (
          <div className="pm-list-scroll">
            <table>
              <thead>
                <tr>
                  {columns.map((c) => <th scope="col" key={c}>{t(c)}</th>)}
                  <td />
                </tr>
              </thead>
              <tbody>
                {paged.shown.map((r) => (
                  <tr key={r.id}>
                    <th scope="row">
                      {r.to ? <Link to={r.to}>{r.name}</Link> : r.name}
                      <small><Link className="pm-list-sub" to={projectPath(r.project.id)}>{r.project.name}</Link>{r.note && ` · ${r.note}`}</small>
                    </th>
                    {r.cells.map((cell, i) => <td key={columns[i + 1]}>{cell}</td>)}
                    <td className="go">{r.to && <Icon name="arrow" />}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <ListPager paged={paged} label={footer} />
      </div>
    </section>
  );
}
