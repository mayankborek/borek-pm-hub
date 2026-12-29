import { useState, type CSSProperties, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { ListPager, usePaged } from '@/features/admin/AdminUi';
import { shortDate } from '@/features/client/format';
import { Icon } from '@/features/client/icons';
import { PortalPending } from '@/features/client/ui';
import { Avatar } from '@/features/tasks/TaskParts';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { FilterSelect } from '@/shared/ui/FilterSelect';
import { useUrlFilter } from '@/shared/useUrlFilter';
import { useCapacity, useWorkload, type Capacity, type CapacityStatus, type PersonCapacity, type PersonRef, type Segment, type Workload, type WorkloadPerson, type WorkloadProject } from './teamApi';
import '@/shared/ui/cardLink.css';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/dashboard.css';
import '@/features/dashboard/pmList.css';
import '@/features/accountManager/amDesk.css';
import './managerTeam.css';

const MONTHS = 12;
/** Projects named under a person; the rest are counted. */
const PROJECTS_SHOWN = 3;
const locale = (lang: string) => (lang === 'de' ? 'de-DE' : 'en-GB');
const num = (lang: string, n: number) => n.toLocaleString(locale(lang), { maximumFractionDigits: 1 });

/** Colour of a load: below 80 %, up to 100 %, above. */
const TONE: Partial<Record<CapacityStatus, 'ok' | 'near' | 'over'>> = { available: 'ok', near_capacity: 'near', overallocated: 'over', conflict: 'over' };
const booked = (s: Segment) => s.reserved_hours > 0 && s.status !== 'unavailable';

/** Team: who has room in the coming months (Capacity) and what everybody has open (Workload, ?view=workload). */
export function ManagerTeamPage() {
  const { t } = usePrefs();
  const [view, setView] = useUrlFilter('view', ['workload']);
  return (
    <section className="workdesk pm-desk pm-list am-desk am-table tm" aria-labelledby="team-title">
      <header className="workdesk-heading">
        <h2 id="team-title">{t('Team')}</h2>
      </header>
      <div className="tm-tabs" role="tablist" aria-label={t('Team')}>
        {([['', 'Capacity'], ['workload', 'Workload']] as const).map(([key, label]) => (
          <button key={label} type="button" role="tab" aria-selected={view === key} onClick={() => setView(key)}>{t(label)}</button>
        ))}
      </div>
      {view === 'workload' ? <WorkloadView /> : <CapacityView />}
    </section>
  );
}

function CapacityView() {
  const query = useCapacity();
  return query.data ? <CapacityList data={query.data} /> : <PortalPending query={query} />;
}

function WorkloadView() {
  const query = useWorkload();
  return query.data ? <WorkloadList data={query.data} /> : <PortalPending query={query} />;
}

interface Tile<F extends string> {
  filter: F;
  label: string;
  value: string | number;
  late?: boolean;
}

/** Number cards that filter the list below, then the list card with its toolbar, table and pages. */
function TeamList<F extends string, R extends { key: string; name: string }>({ tiles, options, rows, matches, title, legend, head, row, empty, wide }: {
  tiles: Tile<F>[];
  options: [F, string, number][];
  rows: R[];
  matches: (row: R, filter: F) => boolean;
  title: string;
  legend?: ReactNode;
  head: ReactNode;
  row: (row: R) => ReactNode;
  empty: string;
  wide?: boolean;
}) {
  const { t } = usePrefs();
  const [filter, setFilter] = useState<F>(options[0][0]);
  const [q, setQ] = useState('');
  const needle = q.trim().toLowerCase();
  const found = rows.filter((r) => matches(r, filter) && (!needle || r.name.toLowerCase().includes(needle)));
  const paged = usePaged(found);
  const change = (next: F, search = q) => {
    setFilter(next);
    setQ(search);
    paged.setPage(1);
  };
  return (
    <>
      <dl className="workdesk-summary" aria-label={t('Metrics overview')}>
        {tiles.map((tile) => (
          <div className="card-link-area" key={tile.label}>
            <dt><button type="button" className="card-link-cover" aria-pressed={filter === tile.filter} onClick={() => change(tile.filter)}>{t(tile.label)}</button></dt>
            <dd className={tile.late ? 'late' : undefined}>{tile.value}</dd>
          </div>
        ))}
      </dl>
      <div className="workdesk-list">
        <div className="workdesk-controls">
          <h3>{t(title)}</h3>
          <div className="pm-list-tools">
            <label className="workdesk-search">
              <Icon name="search" />
              <input type="search" value={q} onChange={(e) => change(filter, e.target.value)} placeholder={t('Search people')} aria-label={t('Search people')} />
            </label>
            <FilterSelect label="Filter people" options={options} value={filter} onChange={(f) => change(f)} />
          </div>
        </div>
        {!found.length ? (
          <div className="workdesk-empty">
            <h3>{t(rows.length ? 'No people match' : empty)}</h3>
            {rows.length > 0 && <button type="button" onClick={() => change(options[0][0], '')}>{t('Clear filters')}</button>}
          </div>
        ) : (
          <>
            {legend}
            <div className="pm-list-scroll">
              <table className={wide ? 'tm-wide' : undefined}>
                <thead><tr>{head}</tr></thead>
                <tbody>{paged.shown.map(row)}</tbody>
              </table>
            </div>
          </>
        )}
        <ListPager paged={paged} label="Showing {from}–{to} of {total} people" />
      </div>
    </>
  );
}

function Person({ person, children }: { person: PersonRef; children?: ReactNode }) {
  return (
    <th scope="row">
      <div className="tm-person">
        <Avatar user={person} round />
        <div>{person.name}{children}</div>
      </div>
    </th>
  );
}

/* ---- Capacity ---- */

/** The timeline starts in the month of today and has twelve equal month columns. */
interface Origin { y: number; m: number }
const originOf = (iso: string): Origin => ({ y: Number(iso.slice(0, 4)), m: Number(iso.slice(5, 7)) - 1 });
/** Position along the timeline, 0 to 1: whole months plus the share of the month gone. */
function position(iso: string, origin: Origin) {
  const { y, m } = originOf(iso);
  const days = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  return ((y - origin.y) * 12 + (m - origin.m) + (Number(iso.slice(8, 10)) - 1) / days) / MONTHS;
}
const nextDay = (iso: string) => new Date(Date.parse(`${iso}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);
/** Same day three months on, or that month's last day: the window the server counts "free within 3 months" in. */
function inThreeMonths(iso: string) {
  const { y, m } = originOf(iso);
  const last = new Date(Date.UTC(y, m + 4, 0)).getUTCDate();
  return new Date(Date.UTC(y, m + 3, Math.min(Number(iso.slice(8, 10)), last))).toISOString().slice(0, 10);
}

type CapacityFilter = 'all' | 'today' | 'soon' | 'over';

function CapacityList({ data }: { data: Capacity }) {
  const { t, lang } = usePrefs();
  const { today, summary, people } = data;
  const origin = originOf(today);
  const soon = inThreeMonths(today);
  const months = Array.from({ length: MONTHS }, (_, i) =>
    new Date(Date.UTC(origin.y, origin.m + i, 1)).toLocaleDateString(locale(lang), { timeZone: 'UTC', month: 'short' }).replace('.', ''));
  const isOver = (e: PersonCapacity) => e.segments.some((s) => TONE[s.status] === 'over' && s.end >= today);
  const over = people.filter(isOver).length;

  return (
    <TeamList<CapacityFilter, PersonCapacity & { key: string; name: string }>
      wide
      title="Planned work"
      empty="No team members yet."
      tiles={[
        { filter: 'all', label: 'Team members', value: people.length },
        { filter: 'today', label: 'Free today', value: summary.free_today },
        { filter: 'soon', label: 'Free within 3 months', value: summary.free_within_3_months },
        { filter: 'over', label: 'Overallocated', value: over, late: over > 0 },
      ]}
      options={[
        ['all', 'All people', people.length],
        ['today', 'Free today', summary.free_today],
        ['soon', 'Free within 3 months', summary.free_within_3_months],
        ['over', 'Overallocated', over],
      ]}
      rows={people.map((e) => ({ ...e, key: e.person.id, name: e.person.name }))}
      matches={(e, filter) =>
        filter === 'today' ? e.free_today : filter === 'soon' ? !!e.next_unallocated_day && e.next_unallocated_day <= soon : filter === 'over' ? isOver(e) : true}
      legend={
        <ul className="tm-legend">
          <li><i className="is-ok" />{t('Below 80% · Capacity available')}</li>
          <li><i className="is-near" />{t('80-100% · At or near capacity')}</li>
          <li><i className="is-over" />{t('Over 100% · Overallocated')}</li>
          <li><i className="is-today" />{t('Today')}</li>
        </ul>
      }
      head={
        <>
          <th scope="col">{t('Team member')}</th>
          <th scope="col" className="tm-time"><div className="tm-months">{months.map((m, i) => <span key={i}>{m}</span>)}</div></th>
        </>
      }
      row={(e) => (
        <tr key={e.key}>
          <Person person={e.person}>
            {e.person.job_title && <small>{t(e.person.job_title)}</small>}
            {e.unplanned_tasks > 0 && (
              <small className="tm-warn" title={t(e.unplanned_tasks === 1 ? '{n} active task without dates or estimate' : '{n} active tasks without dates or estimate', { n: e.unplanned_tasks })}>
                {t(e.unplanned_tasks === 1 ? '{n} task not planned yet' : '{n} tasks not planned yet', { n: e.unplanned_tasks })}
              </small>
            )}
          </Person>
          <td className="tm-time" style={{ '--now': `${position(today, origin) * 100}%` } as CSSProperties}><Timeline e={e} origin={origin} /></td>
        </tr>
      )}
    />
  );
}

/** Twelve months of planned work; what is booked and how full it is shows on each bar. */
function Timeline({ e, origin }: { e: PersonCapacity; origin: Origin }) {
  const { t, lang } = usePrefs();
  const segments = e.segments.filter(booked);
  const first = segments[0];
  const last = segments[segments.length - 1];
  return (
    <div className="tm-track">
      {first && <span>{first.projects.map((p) => p.project.name).join(', ')} · {t('through')} {shortDate(lang, last.end)}</span>}
      {segments.map((s) => {
        const left = Math.max(0, position(s.start, origin));
        const right = Math.min(1, position(nextDay(s.end), origin));
        if (right <= left) return null;
        return (
          <i
            key={s.start}
            className={`is-${TONE[s.status] ?? 'ok'}`}
            style={{ left: `${left * 100}%`, width: `${(right - left) * 100}%` }}
            title={`${s.projects.map((p) => p.project.name).join(', ')} · ${Math.round(s.total_percent ?? 0)}% · ${shortDate(lang, s.start)} – ${shortDate(lang, s.end)}`}
          />
        );
      })}
    </div>
  );
}

/* ---- Workload ---- */

type WorkloadFilter = 'all' | 'overdue' | 'unestimated' | 'estimated';
type WorkloadRow = Omit<WorkloadPerson, 'person'> & { key: string; name: string; person: PersonRef | null };

function WorkloadList({ data }: { data: Workload }) {
  const { t, lang } = usePrefs();
  const { summary, people, unassigned, unassigned_projects } = data;
  const days = (n: number) => (n === 1 ? t('1 day') : t('{n} days', { n: num(lang, n) }));
  const rows: WorkloadRow[] = people.map((p) => ({ ...p, key: p.person.id, name: p.person.name }));
  // Work nobody has yet comes last.
  if (unassigned.open > 0) rows.push({ ...unassigned, key: 'unassigned', name: t('Unassigned'), person: null, projects: unassigned_projects });
  const max = Math.max(0, ...rows.map((r) => r.effort_pd ?? 0));
  const matches = (r: WorkloadRow, filter: WorkloadFilter) =>
    filter === 'overdue' ? r.overdue > 0 : filter === 'unestimated' ? r.unestimated > 0 : filter === 'estimated' ? r.effort_pd !== null : true;
  const count = (filter: WorkloadFilter) => rows.filter((r) => matches(r, filter)).length;

  return (
    <TeamList<WorkloadFilter, WorkloadRow>
      title="Load per person"
      empty="Nobody has open work"
      tiles={[
        { filter: 'all', label: 'Open tasks', value: summary.open },
        { filter: 'overdue', label: 'Overdue tasks', value: summary.overdue, late: summary.overdue > 0 },
        { filter: 'unestimated', label: 'Tasks without estimate', value: summary.unestimated },
        { filter: 'estimated', label: 'Remaining effort', value: days(summary.effort_pd) },
      ]}
      options={[
        ['all', 'All people', rows.length],
        ['overdue', 'With overdue tasks', count('overdue')],
        ['unestimated', 'With tasks not estimated', count('unestimated')],
        ['estimated', 'With remaining effort', count('estimated')],
      ]}
      rows={rows}
      matches={matches}
      head={
        <>
          <th scope="col">{t('Person')}</th>
          <th scope="col">{t('Open')}</th>
          <th scope="col">{t('Overdue')}</th>
          <th scope="col">{t('Not estimated')}</th>
          <th scope="col">{t('Remaining effort')}</th>
        </>
      }
      row={(r) => (
        <tr key={r.key}>
          {r.person
            ? <Person person={r.person}><ProjectNames projects={r.projects} /></Person>
            : <th scope="row"><div className="tm-person"><span className="avatar round tm-nobody" aria-hidden="true">–</span><div>{r.name}<ProjectNames projects={r.projects} /></div></div></th>}
          <td>{r.open}</td>
          <td className={r.overdue ? 'tm-late' : undefined}>{r.overdue}</td>
          <td>{r.unestimated}</td>
          <td>
            {r.effort_pd === null ? '—' : (
              <span className="tm-meter">
                {days(r.effort_pd)}
                <span aria-hidden="true"><i className="is-near" style={{ width: `${max ? (r.effort_pd / max) * 100 : 0}%` }} /></span>
              </span>
            )}
          </td>
        </tr>
      )}
    />
  );
}

function ProjectNames({ projects }: { projects: WorkloadProject[] }) {
  if (!projects.length) return null;
  const more = projects.length - PROJECTS_SHOWN;
  return (
    <small className="tm-projects">
      {projects.slice(0, PROJECTS_SHOWN).map(({ project }) => <Link key={project.id} className="pm-list-sub" to={paths.managerProject(project.id)}>{project.name}</Link>)}
      {more > 0 && <span title={projects.slice(PROJECTS_SHOWN).map((p) => p.project.name).join(', ')}>+{more}</span>}
    </small>
  );
}
