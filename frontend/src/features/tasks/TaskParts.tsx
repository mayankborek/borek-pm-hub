import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useStaffPaths } from '@/app/staffPaths';
import { formatDate } from '@/features/projects/projectUi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import type { StatusCategory, Task, TaskFilter, TaskPriority, TaskStatusOption, UserBrief } from './tasksApi';
import { PRIORITY_OPTIONS } from './PrioritySelect';
import './tasks.css';

const AVATAR_COLORS = ['#673AB7', '#16836F', '#F08C00', '#6B7280'];
export const PRIORITY_LABEL: Record<TaskPriority, string> = {
  highest: 'Highest',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
  lowest: 'Lowest',
};
const CATEGORY_LABEL: Record<StatusCategory, string> = {
  backlog: 'Backlog',
  todo: 'To do',
  in_progress: 'In progress',
  blocked: 'Blocked',
  done: 'Done',
};

// Each user gets their own colour, handed out in first-seen order: the brand palette first, then extra hues
// (dark enough for white initials) so no two users share a colour.
const assignedColors = new Map<string, string>();
const colorFor = (id: string) => {
  let color = assignedColors.get(id);
  if (!color) {
    const n = assignedColors.size;
    color = n < AVATAR_COLORS.length ? AVATAR_COLORS[n] : `hsl(${(n * 137.5) % 360} 55% 38%)`;
    assignedColors.set(id, color);
  }
  return color;
};
// Initials stay white on purple, grey and anything darker; lighter fills (e.g. the orange) switch to dark text.
const inkFor = (color: string) => {
  const m = /^#([0-9a-f]{6})$/i.exec(color);
  if (!m) return '#fff';
  const [r, g, b] = [0, 2, 4].map((i) => {
    const c = parseInt(m[1].slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.2 ? '#1a1d29' : '#fff';
};
const avatarStyle = (id: string) => {
  const background = colorFor(id);
  return { background, color: inkFor(background) };
};
const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join('');

export function Avatar({ user, round }: { user: UserBrief; round?: boolean }) {
  return (
    <span className={round ? 'avatar round' : 'avatar'} style={avatarStyle(user.id)} aria-hidden="true">
      {initials(user.name)}
    </span>
  );
}

export function TaskRow({
  task,
  showProject,
  selected,
  onSelect,
  onDelete,
  onMoveToBoard,
  moving,
}: {
  task: Task;
  showProject?: boolean;
  selected?: boolean;
  onSelect?: (checked: boolean) => void;
  /** Adds a trailing Delete button (PM only). */
  onDelete?: () => void;
  /** Adds a trailing Move to Board button (Backlog rows). */
  onMoveToBoard?: () => void;
  moving?: boolean;
}) {
  const sp = useStaffPaths();
  const { t } = usePrefs();
  return (
    <div className={onDelete || onMoveToBoard ? 'task-row has-actions' : 'task-row'} role="row">
      <div className="task-title" role="cell">
        {onSelect && (
          <input
            type="checkbox"
            className="task-check"
            aria-label={t('Select {key}', { key: task.key })}
            checked={!!selected}
            onChange={(e) => onSelect(e.target.checked)}
          />
        )}
        {showProject ? (
          <span className="task-title-line">
            <Link to={sp.task(task.id)}>
              {task.key} · {task.title}
            </Link>
            {/* A project opens on its Overview first; Backlog and Board are one tab away. */}
            {' · '}
            <Link className="proj-link" to={sp.project(task.project_id)}>
              {task.project_name}
            </Link>
          </span>
        ) : (
          <Link to={sp.task(task.id)}>
            {task.key} · {task.title}
          </Link>
        )}
      </div>
      <div className={`cell-status cat-${task.status.category} st-${task.status.name.toLowerCase().replace(/\s+/g, '-')}`} role="cell">
        {t(task.status.name)}
      </div>
      <div className="cell-muted" role="cell">
        {task.due_date ? formatDate(task.due_date) : '—'}
      </div>
      <div className={`cell-muted cell-priority pr-${task.priority}`} role="cell">
        <img src={(PRIORITY_OPTIONS.find((o) => o.value === task.priority) ?? PRIORITY_OPTIONS[2]).icon} alt="" width={16} height={16} />
        {t(PRIORITY_LABEL[task.priority])}
      </div>
      <div className="cell-assignee cell-muted" role="cell">
        {task.assignee ? (
          <>
            <Avatar user={task.assignee} />
            {task.assignee.name}
          </>
        ) : (
          <>
            <span className="avatar unassigned" aria-hidden="true">
              —
            </span>
            {t('Unassigned')}
          </>
        )}
      </div>
      {(onDelete || onMoveToBoard) && (
        <div className="cell-actions" role="cell">
          {onMoveToBoard && (
            <button
              type="button"
              className="link-btn"
              aria-label={t('Move {key} to Board', { key: task.key })}
              disabled={moving}
              onClick={onMoveToBoard}
            >
              {t(moving ? 'Moving…' : 'Move to Board')}
            </button>
          )}
          {onDelete && (
            <button type="button" className="link-btn task-delete" aria-label={t('Delete {key}', { key: task.key })} onClick={onDelete}>
              {t('Delete')}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export function TaskGroup({
  title,
  count,
  countLabel = 'tasks',
  empty,
  selectAll,
  action,
  footer,
  children,
}: {
  title: string;
  count: number;
  countLabel?: string;
  empty?: string;
  /** Shows the select-all checkbox and collapse chevron in the header (Figma "Board group heading"). */
  selectAll?: { checked: boolean; indeterminate: boolean; onChange: (checked: boolean) => void };
  action?: ReactNode;
  /** Rendered under the rows while the group is open (e.g. the Backlog "Create task" row). */
  footer?: ReactNode;
  children: ReactNode;
}) {
  const { t } = usePrefs();
  const [open, setOpen] = useState(true);
  return (
    <section className="task-group" role="table" aria-label={t(title)}>
      <div className="task-group-head">
        {selectAll && (
          <>
            <input
              type="checkbox"
              className="task-check"
              aria-label={t('Select all tasks')}
              checked={selectAll.checked}
              ref={(el) => {
                if (el) el.indeterminate = selectAll.indeterminate;
              }}
              onChange={(e) => selectAll.onChange(e.target.checked)}
            />
            <button
              type="button"
              className="group-toggle"
              aria-expanded={open}
              aria-label={t(open ? 'Collapse {title}' : 'Expand {title}', { title: t(title) })}
              onClick={() => setOpen(!open)}
            >
              {open ? '⌄' : '›'}
            </button>
          </>
        )}
        <strong>{t(title)}</strong>
        <span>
          {count} {t(countLabel)}
        </span>
        {action && <div className="task-group-action">{action}</div>}
      </div>
      {!open ? null : count === 0 && empty ? <div className="task-group-empty">{t(empty)}</div> : children}
      {open && footer}
    </section>
  );
}

/** Remembers every assignee seen so far, so the quick filters stay put while a filter narrows the list. */
function useSeenAssignees(tasks: Task[]) {
  const [seen, setSeen] = useState<UserBrief[]>([]);
  useEffect(() => {
    setSeen((prev) => {
      const known = new Set(prev.map((u) => u.id));
      const added = tasks.flatMap((t) => (t.assignee && !known.has(t.assignee.id) ? [t.assignee] : []));
      return added.length ? [...prev, ...added.filter((u, i, a) => a.findIndex((x) => x.id === u.id) === i)] : prev;
    });
  }, [tasks]);
  return seen;
}

const PRIORITY_ICON = Object.fromEntries(PRIORITY_OPTIONS.map((o) => [o.value, o.icon])) as Record<TaskPriority, string>;
const CATEGORY_COLOR: Record<StatusCategory, string> = {
  backlog: '#5c6178',
  todo: '#5c6178',
  in_progress: '#124f94',
  blocked: '#ad1f1f',
  done: '#17735E',
};

/** "Filter" button and popover (Figma 603:8883): Priority and Status checkbox groups; picking an option again clears it. */
const STATUS_ORDER = ['to do', 'in progress', 'code review', 'blocked', 'testing', 'done'];

export function FilterMenu({
  filter,
  onChange,
  onClear,
  statuses,
}: {
  filter: TaskFilter;
  onChange: (f: TaskFilter) => void;
  onClear?: () => void;
  statuses: TaskStatusOption[];
}) {
  const { t } = usePrefs();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const byCategory = statuses.length === 0; // all-projects view: status ids differ per project, so filter by category
  const active = (filter.priority ? 1 : 0) + (filter.statusId || filter.category ? 1 : 0);
  const rank = (name: string) => {
    const i = STATUS_ORDER.indexOf(name.trim().toLowerCase());
    return i < 0 ? STATUS_ORDER.length : i;
  };
  const options = statuses.filter((s) => s.category !== 'backlog').sort((a, b) => rank(a.name) - rank(b.name));

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', away);
      document.removeEventListener('keydown', esc);
    };
  }, [open]);

  return (
    <div className="filter-menu" ref={ref}>
      <button type="button" className="input filter-btn" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(!open)}>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true">
          <path d="M2 4h12M4.5 8h7M7 12h2" />
        </svg>
        {t('Filter')}
        {active > 0 && <span className="filter-count">{active}</span>}
        <span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="filter-panel" role="dialog" aria-label={t('Filters')}>
          <div className="filter-head">
            <strong>{t('Filters')}</strong>
            {onClear && active > 0 && (
              <button type="button" className="link-btn" onClick={() => onChange({ ...filter, statusId: '', category: '', priority: '' })}>
                {t('Clear all')}
              </button>
            )}
            <button type="button" className="filter-close" aria-label={t('Close')} onClick={() => setOpen(false)}>
              ✕
            </button>
          </div>
          <div className="filter-group" role="group" aria-label={t('Priority')}>
            <h4>{t('Priority')}</h4>
            {(Object.keys(PRIORITY_LABEL) as TaskPriority[]).map((p) => (
              <label key={p} className="filter-opt">
                <input type="checkbox" checked={filter.priority === p} onChange={() => onChange({ ...filter, priority: filter.priority === p ? '' : p })} />
                <img src={PRIORITY_ICON[p]} alt="" width={16} height={16} />
                {t(PRIORITY_LABEL[p])}
              </label>
            ))}
          </div>
          <div className="filter-group" role="group" aria-label={t('Status')}>
            <h4>{t('Status')}</h4>
            {byCategory
              ? (Object.keys(CATEGORY_LABEL) as StatusCategory[])
                  .filter((c) => c !== 'backlog')
                  .map((c) => (
                    <label key={c} className="filter-opt" style={{ color: CATEGORY_COLOR[c] }}>
                      <input type="checkbox" checked={filter.category === c} onChange={() => onChange({ ...filter, category: filter.category === c ? '' : c })} />
                      {t(CATEGORY_LABEL[c])}
                    </label>
                  ))
              : options.map((s) => (
                  <label key={s.id} className="filter-opt" style={{ color: CATEGORY_COLOR[s.category] }}>
                    <input type="checkbox" checked={filter.statusId === s.id} onChange={() => onChange({ ...filter, statusId: filter.statusId === s.id ? '' : s.id })} />
                    {t(s.name)}
                  </label>
                ))}
          </div>
        </div>
      )}
    </div>
  );
}

export function TaskFilters({
  filter,
  onChange,
  tasks,
  extra,
  onClear,
  combined,
  statuses,
  trailing,
  assigneeChip,
}: {
  /** Replaces the assignee avatar buttons (developer Backlog: the signed-in person's chip). */
  assigneeChip?: ReactNode;
  filter: TaskFilter;
  onChange: (f: TaskFilter) => void;
  tasks: Task[];
  extra?: ReactNode;
  onClear?: () => void;
  /** One "Filter" dropdown holding Priority and Status, instead of two selects. */
  combined?: boolean;
  /** The project's statuses, listed in the combined Filter menu. */
  statuses?: TaskStatusOption[];
  /** Pushed to the far right of the bar (Backlog: Manage phases). */
  trailing?: ReactNode;
}) {
  const { t } = usePrefs();
  const assignees = useSeenAssignees(tasks);
  return (
    <div className="task-filters" role="search">
      <input
        type="search"
        className="input search"
        placeholder={t('Search tasks')}
        aria-label={t('Search tasks')}
        value={filter.q}
        onChange={(e) => onChange({ ...filter, q: e.target.value })}
      />
      {extra}
      {assigneeChip}
      {!assigneeChip && assignees.length > 0 && (
        <div className="avatar-filters" role="group" aria-label={t('Filter by assignee')}>
          <svg className="avatar-glyph" width="14" height="16" viewBox="0 0 14 16" aria-hidden="true"><circle cx="7" cy="4.5" r="3.5" fill="#5c6178" /><path d="M0 16c0-4 3-6 7-6s7 2 7 6z" fill="#5c6178" /></svg>
          {assignees.map((u) => (
            <button
              key={u.id}
              type="button"
              className="avatar round"
              style={avatarStyle(u.id)}
              title={u.name}
              aria-label={t('Assignee {name}', { name: u.name })}
              aria-pressed={filter.assigneeId === u.id}
              onClick={() => onChange({ ...filter, assigneeId: filter.assigneeId === u.id ? '' : u.id })}
            >
              {initials(u.name)}
            </button>
          ))}
        </div>
      )}
      {combined ? (
        <FilterMenu filter={filter} onChange={onChange} onClear={onClear} statuses={statuses ?? []} />
      ) : (
        <>
        <select
          className="input"
          aria-label={t('Filter by status')}
          value={filter.category}
          onChange={(e) => onChange({ ...filter, category: e.target.value as TaskFilter['category'] })}
        >
          <option value="">{t('Status: All')}</option>
          {(Object.keys(CATEGORY_LABEL) as StatusCategory[]).map((c) => (
            <option key={c} value={c}>
              {t(CATEGORY_LABEL[c])}
            </option>
          ))}
        </select>
        <select
          className="input"
          aria-label={t('Filter by priority')}
          value={filter.priority}
          onChange={(e) => onChange({ ...filter, priority: e.target.value as TaskFilter['priority'] })}
        >
          <option value="">{t('Priority: All')}</option>
          {(Object.keys(PRIORITY_LABEL) as TaskPriority[]).map((p) => (
            <option key={p} value={p}>
              {t(PRIORITY_LABEL[p])}
            </option>
          ))}
        </select>
        </>
      )}
      {onClear && (filter.q.trim() || filter.category || filter.statusId || filter.priority || filter.assigneeId) && (
        <button type="button" className="link-btn" onClick={onClear}>
          {t('Clear all')}
        </button>
      )}
      {trailing}
    </div>
  );
}
