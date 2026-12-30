import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import { PROJECT_STATUSES, type ProjectStatus } from '@/features/projects/types';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { FilterSelect } from '@/shared/ui/FilterSelect';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { HealthStatus, useWhy } from './HealthStatus';
import { useRoadmap, useRoadmapTasks, type HealthRow, type LaneMilestone, type LanePhase, type RoadmapLane, type RoadmapTask, type TypeFilter } from './portfolioHealthApi';
import { ProjectName } from './ProjectName';
import { PHASE_STATUS, RoadmapDetails } from './RoadmapDetails';
import { RoadmapTasks } from './RoadmapTasks';
import { placeLabels, stack } from './roadmapLayout';
import { dayNumber, monthDay, ticksOf, type Dates } from './weeks';
import './roadmap.css';

const BAR_ROW = 30;
const BAR = 24;
/** Milestones closer than this (px) would touch, so they share one diamond. */
const TOUCH = 20;
const TASK_STATUS = [['backlog', 'Backlog'], ['todo', 'To do'], ['in_progress', 'In progress'], ['blocked', 'Blocked'], ['done', 'Done']] as const;
type TaskStatus = (typeof TASK_STATUS)[number][0];

/**
 * The Project Roadmap: every shown project (worst first, like the rest of the page) on one timeline of the chosen dates, each
 * with a line on where it stands, and its phases, blockers and deliverables when the row is opened. A lane has a
 * bar per phase and a diamond with name and date per milestone; the red line is today. The track is fluid, so there is
 * no horizontal scroll. One line of milestone names is shown, the most pressing first; all of them are in the opened row.
 * With a week or own dates (`withTasks`) the tasks of those dates are drawn too, and can be filtered by person and status.
 */
export function PortfolioRoadmap({ type, dates, withTasks, rows, highlight }: { type: TypeFilter; dates: Dates; withTasks: boolean; rows: HealthRow[]; highlight: string | null }) {
  const { t } = usePrefs();
  const roadmap = useRoadmap({ type, from: dates.from, to: dates.to });
  const tasks = useRoadmapTasks(dates, withTasks);
  const [person, setPerson] = useState('all');
  const [taskStatus, setTaskStatus] = useState<TaskStatus | 'all'>('all');
  const [q, setQ] = useState('');
  const [status, setStatus] = useState<ProjectStatus | 'all'>('all');
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set(highlight ? [highlight] : []));

  const needle = q.trim().toLowerCase();

  // Only the listed projects count: the tasks call also returns projects someone merely works in.
  const listed = new Set(rows.map((r) => r.project_id));
  const all = withTasks ? (tasks.data ?? []).filter((x) => listed.has(x.project_id)) : [];
  const people = [...new Map(all.filter((x) => x.assignee_id).map((x) => [x.assignee_id!, x.assignee_name ?? ''])).entries()].sort((a, b) => a[1].localeCompare(b[1]));
  // A person without tasks in the newly chosen dates is no longer offered, so the filter falls back to everyone.
  const chosen = person === 'none' || people.some(([id]) => id === person) ? person : 'all';
  const narrowed = withTasks && (chosen !== 'all' || taskStatus !== 'all');
  const matching = all.filter((x) => (chosen === 'all' || (x.assignee_id ?? 'none') === chosen) && (taskStatus === 'all' || x.status_category === taskStatus));
  const busy = new Set(matching.map((x) => x.project_id));
  const found = rows.filter((r) => (!narrowed || busy.has(r.project_id)) && (!needle || r.name.toLowerCase().includes(needle) || r.code.toLowerCase().includes(needle)));
  const statuses = PROJECT_STATUSES.filter((s) => s === status || rows.some((r) => r.status === s));
  const shown = found.filter((r) => status === 'all' || r.status === status);
  const visible = new Set(shown.map((r) => r.project_id));
  const counted = matching.filter((x) => visible.has(x.project_id));
  const allOpen = shown.length > 0 && shown.every((r) => open.has(r.project_id));
  const toggle = (id: string) =>
    setOpen((was) => {
      const next = new Set(was);
      if (!next.delete(id)) next.add(id);
      return next;
    });

  return (
    <section className="ph-card rm" aria-labelledby="ph-rm-title">
      <header className="rm-head">
        <h2 id="ph-rm-title">{t('Project Roadmap')}</h2>
        <div className="rm-tools">
          <input type="search" className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Search projects')} aria-label={t('Search projects')} />
          <FilterSelect label="Project status" options={[['all', 'All statuses', found.length], ...statuses.map((s) => [s, STATUS_LABEL[s], found.filter((r) => r.status === s).length] as const)]} value={status} onChange={setStatus} />
          {withTasks && (
            <>
              <FilterSelect label="Team members" options={[['all', 'All team members'], ...people, ['none', 'Unassigned']]} value={chosen} onChange={setPerson} />
              <FilterSelect label="Task status" options={[['all', 'All task statuses'], ...TASK_STATUS]} value={taskStatus} onChange={setTaskStatus} />
            </>
          )}
          <button type="button" className="btn secondary" disabled={shown.length === 0} onClick={() => setOpen(allOpen ? new Set() : new Set(shown.map((r) => r.project_id)))}>{t(allOpen ? 'Collapse all' : 'Expand all')}</button>
        </div>
        {withTasks && tasks.data && (
          <p className="rm-counts">
            {t('Tasks')} <b>{counted.length}</b>
            {TASK_STATUS.map(([key, label]) => <span key={key}>{t(label)} <b>{counted.filter((x) => x.status_category === key).length}</b></span>)}
          </p>
        )}
        {withTasks && tasks.isError && (
          <p className="rm-counts" role="alert">{t('Could not load the tasks.')} <button type="button" className="ph-edit" onClick={() => void tasks.refetch()}>{t('Try again')}</button></p>
        )}
      </header>
      {roadmap.isError ? (
        <ErrorState title="We couldn’t load the roadmap" onRetry={() => void roadmap.refetch()} />
      ) : !roadmap.data ? (
        <LoadingState title="Loading roadmap" />
      ) : shown.length === 0 ? (
        <p className="ph-sub">{t('No project matches this search.')}</p>
      ) : (
        // While another period loads, the lanes on screen are still the old ones: draw them on their own window.
        <Chart rows={shown} open={open} onToggle={toggle} lanes={roadmap.data.projects} tasks={roadmap.data.range_start === dates.from && roadmap.data.range_end === dates.to ? matching : []} today={roadmap.data.today} from={roadmap.data.range_start} to={roadmap.data.range_end} highlight={highlight} />
      )}
      <ul className="rm-legend">
        <li><i className="rm-key done" />{t('Phase done')}</li>
        <li><i className="rm-key active" />{t('In progress, share done')}</li>
        <li><i className="rm-key plan" />{t('Planned')}</li>
        <li><i className="rm-diamond reached" />{t('Milestone reached')}</li>
        <li><i className="rm-diamond" />{t('Milestone ahead')}</li>
        <li><i className="rm-diamond late" />{t('Milestone late')}</li>
        {withTasks && <li><i className="rm-key blocked" />{t('Task blocked')}</li>}
      </ul>
    </section>
  );
}

interface Scale {
  width: number;
  /** Where a day begins, as a share of the track, 0-1, not clamped. */
  at: (iso: string) => number;
  /** The middle of a day: milestones and today are points, not spans. */
  mid: (iso: string) => number;
  from: string;
  to: string;
  today: string;
}

function Chart({ rows, open, onToggle, lanes, tasks, today, from, to, highlight }: { rows: HealthRow[]; open: ReadonlySet<string>; onToggle: (id: string) => void; lanes: RoadmapLane[]; tasks: RoadmapTask[]; today: string; from: string; to: string; highlight: string | null }) {
  const { t, lang } = usePrefs();
  const [track, width] = useWidth();
  const start = dayNumber(from);
  const span = dayNumber(to) + 1 - start;
  const at = (iso: string) => (dayNumber(iso) - start) / span;
  const mid = (iso: string) => at(iso) + 0.5 / span;
  const left = (iso: string) => `${at(iso) * 100}%`;
  const now = mid(today);
  const { unit, ticks } = ticksOf({ from, to });
  const room = width / Math.max(1, ticks.length);
  const todayVisible = now >= 0 && now <= 1;
  const edge = now > 0.93 ? ' end' : now < 0.07 ? ' begin' : '';
  const byId = new Map(lanes.map((l) => [l.project_id, l]));
  const format = (iso: string, options: Intl.DateTimeFormatOptions) => new Date(`${iso}T00:00:00Z`).toLocaleDateString(lang, { ...options, timeZone: 'UTC' });
  /** Stronger lines: quarters among months, Mondays among days. */
  const strong = (iso: string, i: number) => i === 0 || (unit === 'month' ? (Number(iso.slice(5, 7)) - 1) % 3 === 0 : unit === 'day' && format(iso, { weekday: 'short' }) === format('2024-01-01', { weekday: 'short' }));
  const tick = (iso: string, i: number) => {
    if (unit === 'day') return <><b>{format(iso, { weekday: room < 32 ? 'narrow' : 'short' })}</b><small>{room < 56 ? Number(iso.slice(8)) : monthDay(iso, lang)}</small></>;
    if (unit === 'week') return room >= 52 || i % 2 === 0 ? <small>{monthDay(iso, lang)}</small> : null;
    return room >= 37 || strong(iso, i) ? <small>{format(iso, i === 0 || iso.slice(5, 7) === '01' ? { month: 'short', year: 'numeric' } : { month: room < 80 ? 'short' : 'long' })}</small> : null;
  };

  const guides = (
    <>
      {ticks.map((d, i) => <i key={d} className={`rm-line${strong(d, i) ? ' quarter' : ''}`} style={{ left: left(d) }} />)}
      {todayVisible && <i className="rm-line today" style={{ left: `${now * 100}%` }} />}
    </>
  );

  return (
    <div className="rm-chart">
      <div className="rm-row rm-axis">
        <span className="rm-name">{t('Project')}</span>
        <span className="rm-now">{t('Where it stands')}</span>
        <div className={`rm-track ${unit}`} ref={track}>
          {ticks.map((d, i) => <span key={d} style={{ left: left(d) }}>{tick(d, i)}</span>)}
          {todayVisible && <em className={`rm-today${edge}`} style={{ left: `${now * 100}%` }}>{t('Today')}, {monthDay(today, lang)}</em>}
        </div>
      </div>
      {rows.map((row) => (
        <Lane key={row.project_id} row={row} lane={byId.get(row.project_id)} tasks={tasks.filter((x) => x.project_id === row.project_id)} scale={{ width, at, mid, from, to, today }} guides={guides} highlight={highlight === row.project_id} open={open.has(row.project_id)} onToggle={() => onToggle(row.project_id)} />
      ))}
    </div>
  );
}

function Lane({ row, lane, tasks, scale, guides, highlight, open, onToggle }: { row: HealthRow; lane: RoadmapLane | undefined; tasks: RoadmapTask[]; scale: Scale; guides: ReactNode; highlight: boolean; open: boolean; onToggle: () => void }) {
  const { t } = usePrefs();
  const why = useWhy();
  const id = useId();
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (highlight) ref.current?.scrollIntoView({ block: 'start' });
  }, [highlight]);

  return (
    <section ref={ref} className={`rm-row rm-lane${highlight ? ' highlight' : ''}`} aria-label={row.name}>
      <div className="rm-name">
        <strong><ProjectName id={row.project_id} name={row.name} /></strong>
        <span>{row.code}, {t(STATUS_LABEL[row.status as ProjectStatus])}</span>
        <HealthStatus level={row.health.level} reason={row.health.reasons.length ? why(row, scale.today) : undefined} />
      </div>
      {lane && <Facts lane={lane} />}
      <div className="rm-track">
        {guides}
        {lane && lane.phases.length + lane.milestones.length > 0 ? (
          <Plan lane={lane} scale={scale} />
        ) : tasks.some((x) => x.start_date || x.due_date) ? null : (
          <p className="rm-none">
            {t(lane?.has_dates ? 'Nothing planned in this period' : 'No dates yet')}
            {!lane?.has_dates && row.can_edit && <PlanLink id={row.project_id} />}
          </p>
        )}
        {tasks.length > 0 && <RoadmapTasks projectId={row.project_id} tasks={tasks} width={scale.width} at={scale.at} />}
      </div>
      <button type="button" className="rm-toggle" aria-expanded={open} aria-controls={id} aria-label={`${t('Details')}, ${row.name}`} title={t('Details')} onClick={onToggle}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
      </button>
      {/* Mounts, and loads, only while open. */}
      <div id={id} className="rm-open" hidden={!open}>{open && <RoadmapDetails projectId={row.project_id} />}</div>
    </section>
  );
}

/** Where the project stands today, whatever the shown period: progress, phase, what comes next, and only what is wrong. */
function Facts({ lane }: { lane: RoadmapLane }) {
  const { t, lang } = usePrefs();
  const { signals, current_phases: now, next_phase: later, next_milestone: next, late_milestones: late } = lane;
  const phase = now.length
    ? { label: now.length === 1 ? 'Phase' : 'Phases', text: now.map((p) => p.name).join(', ') }
    : later
      ? { label: 'Next phase', text: `${later.name}, ${monthDay(later.start_date, lang)}` }
      : lane.phases_total > 0
        ? { label: 'Phase', text: t('All phases completed') }
        : null;
  const wrong = [
    signals.blockers ? t(signals.blockers === 1 ? '1 blocker' : '{n} blockers', { n: signals.blockers }) : null,
    late > 0 ? t(late === 1 ? '1 milestone overdue' : '{n} milestones overdue', { n: late }) : null,
  ].filter(Boolean);
  return (
    <div className="rm-now">
      {lane.progress === null ? (
        <span>{t('No tasks yet')}</span>
      ) : (
        <span className="rm-progress">
          <span className="rm-minibar" aria-hidden="true"><i style={{ width: `${lane.progress}%` }} /></span>
          <b>{lane.progress}%</b> {t('{a} of {b} tasks', { a: lane.tasks_done, b: lane.tasks_total })}
        </span>
      )}
      {phase && <span>{t(phase.label)} <b>{phase.text}</b></span>}
      {next && <span>{t('Next milestone')} <b>{next.name}, {monthDay(next.due_date, lang)}</b></span>}
      {wrong.length > 0 && <strong className="rm-wrong">{wrong.join(', ')}</strong>}
    </div>
  );
}

/** Only PMs plan milestones, on their project's own page. */
function PlanLink({ id }: { id: string }) {
  const { t } = usePrefs();
  return useAuth().user?.role === 'pm' ? <Link to={paths.projectMilestones(id)}>{t('Plan milestones')}</Link> : null;
}

const byDue = (a: LaneMilestone, b: LaneMilestone) => a.due_date.localeCompare(b.due_date);
const clamp = (n: number) => Math.min(1, Math.max(0, n));

/** Which names matter most when there is no room for all: the next milestone, then late ones, later ones, reached ones. */
const pressing = (all: LaneMilestone[][]) => {
  const of = (marker: LaneMilestone['marker']) => all.filter(([m]) => m.marker === marker);
  const ahead = of('ahead');
  return [...ahead.slice(0, 1), ...of('late'), ...ahead.slice(1), ...of('reached').reverse()];
};

/** Milestones in date order, those that would touch the one before and mean the same (late, ahead, reached) together. */
const together = (all: LaneMilestone[], x: (m: LaneMilestone) => number) => {
  const groups: LaneMilestone[][] = [];
  for (const m of all) {
    const last = groups[groups.length - 1];
    if (last && last[0].marker === m.marker && x(m) - x(last[last.length - 1]) < TOUCH) last.push(m);
    else groups.push([m]);
  }
  return groups;
};

function Plan({ lane, scale }: { lane: RoadmapLane; scale: Scale }) {
  const { t, lang } = usePrefs();
  const { mid, width, today } = scale;
  const phases = [...lane.phases].sort((a, b) => a.start_date.localeCompare(b.start_date));
  const x = (m: LaneMilestone) => mid(m.due_date) * width;
  const milestones = pressing(together([...lane.milestones].sort(byDue), x));
  const barRows = stack(phases.map((p) => ({ start: dayNumber(p.start_date), end: dayNumber(p.end_date) })), 1);
  const barsHeight = phases.length ? (Math.max(...barRows) + 1) * BAR_ROW : 0;

  const when = (m: LaneMilestone) => (m.marker === 'late' ? t('Late, was {date}', { date: monthDay(m.due_date, lang) }) : monthDay(m.due_date, lang));
  const text = ([m, ...more]: LaneMilestone[]) => (more.length ? t('{date}, {n} more', { date: when(m), n: more.length }) : when(m));
  const now = mid(today);
  const labels = placeLabels(milestones.map((group) => ({ x: x(group[0]), lines: [group[0].name, text(group)] })), width, now >= 0 && now <= 1 ? now * width : null);

  return (
    <div className="rm-plan" style={{ height: barsHeight + (milestones.length ? 54 : 0) }}>
      {phases.map((p, i) => <PhaseBar key={p.id} phase={p} scale={scale} top={barRows[i] * BAR_ROW} />)}
      <ul>
        {milestones.map((group, i) => {
          const [m] = group;
          const label = labels[i];
          return (
            <li key={m.id} className={m.marker} title={group.map((g) => `${g.name}, ${when(g)}`).join('\n')}>
              <i className={`rm-diamond ${m.marker}`} style={{ left: `${mid(m.due_date) * 100}%`, top: barsHeight + 2 }} aria-hidden="true" />
              {/* Without room for the name it stays in the tooltip, for screen readers and in the opened row. */}
              <span className={label ? 'rm-mlabel' : 'ph-sr'} style={label ? { left: label.left, width: label.width, top: barsHeight + 19, textAlign: label.align } : undefined}>
                <MilestoneText milestone={m} when={text(group)} />
              </span>
              {group.length > 1 && <span className="ph-sr">{group.slice(1).map((g) => `${g.name}, ${when(g)}`).join('; ')}</span>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function MilestoneText({ milestone, when }: { milestone: LaneMilestone; when: string }) {
  const { t } = usePrefs();
  return (
    <>
      <span>{milestone.name}</span>
      <small>{when}{milestone.marker === 'reached' && <span className="ph-sr"> {t('Reached')}</span>}</small>
    </>
  );
}

function PhaseBar({ phase, scale, top }: { phase: LanePhase; scale: Scale; top: number }) {
  const { t, lang } = usePrefs();
  const { at, from, to } = scale;
  const start = clamp(at(phase.start_date));
  const end = clamp(at(phase.end_date) + 1 / (dayNumber(to) + 1 - dayNumber(from)));
  const done = phase.status === 'completed';
  const share = phase.progress ?? 0;
  const state = done ? 'done' : phase.status === 'in_progress' ? 'active' : 'plan';
  // The status is the server's; a phase without tasks has no share to tell.
  const text = `${phase.name}, ${monthDay(phase.start_date, lang)} – ${monthDay(phase.end_date, lang)}, ${t(PHASE_STATUS[phase.status])}${phase.progress === null ? '' : `, ${t('{a}% done', { a: share })}`}`;
  // The done share belongs to the whole phase: when the phase starts or ends outside the window, only its visible part shows.
  const fullStart = at(phase.start_date);
  const fullEnd = at(phase.end_date) + 1 / (dayNumber(to) + 1 - dayNumber(from));
  const filled = clamp((fullStart + ((fullEnd - fullStart) * share) / 100 - start) / Math.max(end - start, 1e-6));
  return (
    <div
      className={`rm-bar ${state}${fullStart < 0 ? ' cut-start' : ''}${fullEnd > 1.0001 ? ' cut-end' : ''}`}
      style={{ left: `${start * 100}%`, width: `max(6px, calc(${(end - start) * 100}% - 3px))`, height: BAR, top }}
      role="img"
      aria-label={text}
      title={text}
    >
      {(end - start) * scale.width >= 44 && <span>{phase.name}</span>}
      {state === 'active' && share > 0 && <i style={{ width: `${filled * 100}%` }} />}
    </div>
  );
}

/** The live width of an element, for placing labels. */
function useWidth() {
  const [width, setWidth] = useState(0);
  const observer = useRef<ResizeObserver | null>(null);
  const ref = useCallback((el: HTMLElement | null) => {
    observer.current?.disconnect();
    observer.current = null;
    if (!el) return;
    setWidth(el.clientWidth);
    observer.current = new ResizeObserver(() => setWidth(el.clientWidth));
    observer.current.observe(el);
  }, []);
  return [ref, width] as const;
}
