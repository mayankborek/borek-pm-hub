import { useEffect, useMemo, useState, type CSSProperties } from 'react';
import { Link } from 'react-router-dom';
import { tasksReadOnly } from '@/features/auth/roles';
import { useAuth } from '@/features/auth/AuthContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { QuickCreateTask } from '@/features/tasks/QuickCreateTask';
import { useTaskLink } from '@/features/tasks/taskLink';
import { Avatar, PRIORITY_LABEL, TaskFilters } from '@/features/tasks/TaskParts';
import { Avatar as DevAvatar } from '@/features/developer/devUi';
import { isFiltered, useUrlFilter } from '@/features/tasks/useUrlFilter';
import { useDeleteTask, useMoveTask, useProjectMembers, useProjectStatuses, useProjectTasks, type AssignableUser, type Task } from '@/features/tasks/tasksApi';
import { describeApiError } from '@/shared/api/client';
import { EXPORT_FORMATS, exportFilter, exportTasks, type ExportFormat } from '@/features/tasks/jiraApi';
import { JiraImportDialog } from '@/features/tasks/JiraImportDialog';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { MemberPicker, initialsOf } from './MemberPicker';
import { useAddMember, useRemoveMember } from './projectsApi';
import { useProjectContext } from './ProjectLayout';
import { formatDate } from './projectUi';
import { dotColor } from './statusDot';
import './backlog.css';

const PER_PAGE = 10;

interface RowAction { text: string; onClick: (t: Task) => void; busy?: string; disabled?: boolean }

/** Task table of the Backlog tab: status and priority coloured like the Board, and the whole row opens the task. */
function WorkTable({ tasks, label, empty, dots, actions = [] }: { tasks: Task[]; label: string; empty: string; dots: Map<string, string>; actions?: RowAction[] }) {
  const taskLink = useTaskLink();
  const { t: tr } = usePrefs();
  const today = new Date().toLocaleDateString('sv-SE'); // local yyyy-mm-dd
  if (tasks.length === 0) return <p className="bl-empty">{empty}</p>;
  return (
    <div className="scroll">
      <table aria-label={label}>
        <colgroup>
          <col className="c-key" /><col /><col className="c-status" /><col className="c-pri" /><col className="c-due" /><col className="c-who" />
          {actions.length > 0 && <col className="c-act" />}
        </colgroup>
        <thead>
          <tr>
            <th scope="col">{tr('Key')}</th>
            <th scope="col">{tr('Task')}</th>
            <th scope="col">{tr('Status')}</th>
            <th scope="col">{tr('Priority')}</th>
            <th scope="col">{tr('Due date')}</th>
            <th scope="col">{tr('Assignee')}</th>
            {actions.length > 0 && <th scope="col"><span className="sr-only">{tr('Actions')}</span></th>}
          </tr>
        </thead>
        <tbody>
          {tasks.map((k) => {
            const done = k.status.category === 'done';
            return (
              <tr key={k.id} className={done ? 'is-done' : undefined}>
                <td className="bl-key">{k.key}</td>
                <th scope="row"><Link {...taskLink(k.id)} title={k.title}>{k.title}</Link></th>
                <td><span className="bl-status" style={{ '--dot': dots.get(k.status.id) ?? '#94a3b8' } as CSSProperties}>{tr(k.status.name)}</span></td>
                <td><span className={`bl-prio is-${k.priority}`}>{tr(PRIORITY_LABEL[k.priority])}</span></td>
                <td className={!done && k.due_date && k.due_date < today ? 'late' : undefined}>
                  {k.due_date ? <time dateTime={k.due_date}>{formatDate(k.due_date, true)}</time> : '—'}
                </td>
                <td>{k.assignee ? <span className="who"><Avatar user={k.assignee} round />{k.assignee.name}</span> : tr('Unassigned')}</td>
                {actions.length > 0 && (
                  <td className="bl-acts">
                    {actions.map((a) => (
                      <button key={a.text} type="button" className="row-act" disabled={a.disabled || a.busy === k.id} onClick={() => a.onClick(k)}>{a.text}</button>
                    ))}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Pager line and page buttons. */
function SheetPager({ label, page, total, size, onPage }: { label: string; page: number; total: number; size: number; onPage: (p: number) => void }) {
  const { t: tr } = usePrefs();
  const pages = Math.max(1, Math.ceil(total / size));
  const from = total ? (page - 1) * size + 1 : 0;
  const to = Math.min(total, page * size);
  return (
    <div className="pager">
      <p>{tr('Showing {from}–{to} of {total} tasks · {n} per page', { from, to, total, n: size })}</p>
      <nav aria-label={label}>
        <button type="button" className="arrow" aria-label={tr('Previous page')} disabled={page <= 1} onClick={() => onPage(page - 1)}>‹</button>
        {Array.from({ length: pages }, (_, i) => i + 1).map((n) => (
          <button key={n} type="button" aria-current={n === page ? 'page' : undefined} onClick={() => onPage(n)}>{n}</button>
        ))}
        <button type="button" className="arrow" aria-label={tr('Next page')} disabled={page >= pages} onClick={() => onPage(page + 1)}>›</button>
      </nav>
    </div>
  );
}

/** Backlog tab: a Board sheet (planned work, 10 per page) above the Backlog sheet; new tasks land in Backlog by default. */
export function ProjectListPage() {
  const project = useProjectContext();
  const [creating, setCreating] = useState(false);
  const [page, setPage] = useState(1);
  const { user } = useAuth();
  const isPm = user?.role === 'pm';
  const dev = user?.role === 'developer';
  const readOnly = tasksReadOnly(user?.role);
  const [backlogPage, setBacklogPage] = useState(1);
  const url = useUrlFilter();
  const { filter, setFilter, clear } = url;
  // A developer sees their own tasks until they remove the assignee chip (`person=all`).
  const mine = (f: typeof filter) => (dev ? { ...f, assigneeId: f.assigneeId === 'all' ? '' : f.assigneeId || user?.id || '' } : f);
  const applied = mine(url.applied);
  const { data: statuses } = useProjectStatuses(project.id);
  const { data, isPending, isError, refetch } = useProjectTasks(project.id, applied);

  const backlog = useMemo(() => (data?.items ?? []).filter((t) => t.status.category === 'backlog'), [data]);
  const board = useMemo(() => (data?.items ?? []).filter((t) => t.status.category !== 'backlog'), [data]);
  const { t: tr } = usePrefs();
  const toast = useToast();
  const moveTask = useMoveTask();
  const deleteTask = useDeleteTask();
  const [importing, setImporting] = useState(false);
  const [menu, setMenu] = useState(false);
  const [exporting, setExporting] = useState(false);

  const pages = Math.max(1, Math.ceil(board.length / PER_PAGE));
  const current = Math.min(page, pages);
  const shown = board.slice((current - 1) * PER_PAGE, current * PER_PAGE);
  const filterKey = JSON.stringify(applied);
  useEffect(() => { setPage(1); setBacklogPage(1); }, [filterKey]);

  // A planned task starts in the first "To do" status, else the first non-Backlog status on the Board.
  const boardStatuses = [...(statuses ?? [])].filter((s) => s.category !== 'backlog').sort((a, b) => (a.position ?? 0) - (b.position ?? 0));
  const dots = new Map(boardStatuses.map((s, i) => [s.id, dotColor(boardStatuses, i)]));
  const target = boardStatuses.find((s) => s.category === 'todo') ?? boardStatuses[0];
  const backlogStatus = [...(statuses ?? [])].filter((s) => s.category === 'backlog').sort((a, b) => (a.position ?? 0) - (b.position ?? 0))[0];

  const moveTo = (task: Task, status: { id: string } | undefined, ok: string, missing: string, failed: string) => {
    if (!status) {
      toast.error(tr(missing));
      return;
    }
    moveTask.mutate(
      { task, statusId: status.id },
      {
        onSuccess: () => toast.success(tr(ok, { key: task.key })),
        onError: (e) => toast.error(describeApiError(e, tr(failed))),
      },
    );
  };
  const moveToBacklog = (task: Task) =>
    moveTo(task, backlogStatus, '{key} moved to the Backlog.', 'This project has no Backlog status to move the task to.', 'Could not move the task to the Backlog.');
  const moveToBoard = (task: Task) =>
    moveTo(task, target, '{key} moved to the Board.', 'This project has no Board status to move the task to.', 'Could not move the task to the Board.');
  const busy = moveTask.isPending ? moveTask.variables?.task.id : undefined;
  const removeTask = (task: Task) => {
    if (!window.confirm(tr('Delete {key} · {title}?', { key: task.key, title: task.title }))) return;
    deleteTask.mutate(task.id, {
      onSuccess: () => toast.success(tr('{key} deleted.', { key: task.key })),
      onError: (e) => toast.error(describeApiError(e, tr('Could not delete the task.'))),
    });
  };
  // Exports what the two sheets show: this project's tasks with the filters that are on.
  const runExport = (format: ExportFormat) => {
    setMenu(false);
    setExporting(true);
    exportTasks({ project_id: project.id, filter: exportFilter(applied), format })
      .catch((e) => toast.error(describeApiError(e, tr('Could not export tasks.'))))
      .finally(() => setExporting(false));
  };

  if (isPending) return <LoadingState title="Loading tasks" text="Fetching this project’s tasks." />;
  if (isError) return <ErrorState title="We couldn’t load tasks" text="Check your connection and try again." onRetry={() => void refetch()} />;

  const filtered = isFiltered(applied);
  const boardActions = isPm ? [{ text: tr('Move to Backlog'), onClick: moveToBacklog, busy }, { text: tr('Delete'), onClick: removeTask }] : [];
  const backlogActions = isPm ? [{ text: tr('Move to Board'), onClick: moveToBoard, busy }, { text: tr('Delete'), onClick: removeTask }] : [];
  const backlogPages = Math.max(1, Math.ceil(backlog.length / PER_PAGE));
  const backlogCurrent = Math.min(backlogPage, backlogPages);
  const backlogShown = backlog.slice((backlogCurrent - 1) * PER_PAGE, backlogCurrent * PER_PAGE);

  return (
    <div className="task-list-page bl2">
      {!dev && (
        <div className="bl-toolbar">
          <div className="export-menu">
            <button
              type="button"
              className="btn secondary"
              aria-haspopup="menu"
              aria-expanded={menu}
              disabled={exporting}
              onClick={() => setMenu((o) => !o)}
              onKeyDown={(e) => e.key === 'Escape' && setMenu(false)}
            >
              {tr(exporting ? 'Exporting…' : isPm ? 'Import / Export' : 'Export')} ▾
            </button>
            {menu && (
              <ul className="export-list" role="menu">
                {isPm && (
                  <li role="none">
                    <button type="button" role="menuitem" onClick={() => { setMenu(false); setImporting(true); }}>{tr('Import from XLSX or CSV')}</button>
                  </li>
                )}
                {EXPORT_FORMATS.map((f) => (
                  <li key={f} role="none">
                    <button type="button" role="menuitem" disabled={data.items.length === 0} onClick={() => runExport(f)}>{tr('Export as {format}', { format: f.toUpperCase() })}</button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
      <TaskFilters
        filter={mine(filter)}
        assigneeChip={dev && user && mine(filter).assigneeId === user.id ? (
          <span className="dv-chip">
            <DevAvatar name={user.name} size={21} solid />
            <span>{user.name}</span>
            <button type="button" aria-label={tr('Show everyone’s tasks')} onClick={() => setFilter({ ...filter, assigneeId: 'all' })}>×</button>
          </span>
        ) : undefined}
        onChange={(f) => setFilter(dev && !f.assigneeId && filter.assigneeId === 'all' ? { ...f, assigneeId: 'all' } : f)}
        onClear={clear}
        tasks={data.items}
        combined
        statuses={statuses}
      />
      <section className="sheet" aria-label={tr('Board')}>
        <div className="bl-head">
          <h2>{tr('Board')}</h2>
          <span className="bl-count">{board.length}</span>
        </div>
        <WorkTable tasks={shown} label={tr('Board')} dots={dots} actions={boardActions} empty={tr(filtered ? 'No matching board tasks. Try changing or clearing the filters.' : 'No tasks on the Board yet.')} />
        {board.length > PER_PAGE && <SheetPager label={tr('Pagination')} page={current} total={board.length} size={PER_PAGE} onPage={setPage} />}
      </section>
      <section className="sheet backlog" aria-label={tr('Backlog')}>
        <div className="bl-head">
          <h2>{tr('Backlog')}</h2>
          <span className="bl-count">{backlog.length}</span>
          {!readOnly && (
            <button type="button" className="bl-create" onClick={() => setCreating(true)}>
              <span aria-hidden="true">＋</span> {tr('Create task')}
            </button>
          )}
        </div>
        <WorkTable tasks={backlogShown} label={tr('Backlog')} dots={dots} actions={backlogActions} empty={tr(filtered ? 'No matching backlog tasks. Try changing or clearing the filters.' : 'No backlog tasks yet. Tasks here stay off the Board until planned.')} />
        {backlog.length > PER_PAGE && <SheetPager label={tr('Backlog pages')} page={backlogCurrent} total={backlog.length} size={PER_PAGE} onPage={setBacklogPage} />}
      </section>
      {importing && <JiraImportDialog projects={[project]} defaultProjectId={project.id} onClose={() => setImporting(false)} />}
      {creating && <QuickCreateTask projectId={project.id} statuses={statuses} onClose={() => setCreating(false)} />}
    </div>
  );
}

/** Members tab: who is on the project. A PM adds people through the picker and removes them with the chip's ×. */
export function ProjectMembersPage() {
  const project = useProjectContext();
  const { t: tr } = usePrefs();
  const toast = useToast();
  const isPm = useAuth().user?.role === 'pm';
  const { data, isPending, isError, refetch } = useProjectMembers(project.id);
  const add = useAddMember(project.id);
  const remove = useRemoveMember(project.id);

  if (isPending) return <LoadingState title="Loading members" text="Fetching this project’s members." />;
  if (isError) return <ErrorState title="We couldn’t load members" text="Check your connection and try again." onRetry={() => void refetch()} />;

  const current: AssignableUser[] = data.map((m) => ({ id: m.user_id, name: m.name, email: m.email, role: 'developer' }));
  const onChange = (next: AssignableUser[]) => {
    const before = new Set(current.map((u) => u.id));
    const after = new Set(next.map((u) => u.id));
    next.filter((u) => !before.has(u.id)).forEach((u) =>
      add.mutate(u.id, { onError: (e) => toast.error(describeApiError(e, tr('Could not add the member.'))) }),
    );
    current.filter((u) => !after.has(u.id)).forEach((u) =>
      remove.mutate(u.id, { onError: (e) => toast.error(describeApiError(e, tr('Could not remove the member.'))) }),
    );
  };

  return (
    <section className="sheet" aria-label={tr('Members')}>
      <h2>{tr('Members')}</h2>
      {isPm ? (
        <MemberPicker selected={current} onChange={onChange} />
      ) : data.length === 0 ? (
        <p className="sheet-empty">{tr('No members yet.')}</p>
      ) : (
        <ul className="chips" aria-label={tr('Members')}>
          {data.map((m) => (
            <li className="chip" key={m.user_id}>
              <span className="chip-av" aria-hidden="true">{initialsOf(m.name)}</span>
              <span className="chip-name">{m.name}</span>
              <span className="muted small">{m.email}</span>
            </li>
          ))}
        </ul>
      )}
      {isPm && data.length === 0 && <p className="sheet-empty">{tr('No members yet.')}</p>}
    </section>
  );
}
