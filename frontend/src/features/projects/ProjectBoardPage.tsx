import { useEffect, useMemo, useState, type CSSProperties } from 'react';
import { Link } from 'react-router-dom';
import { tasksReadOnly } from '@/features/auth/roles';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { BlockedDialog } from '@/features/tasks/BlockedDialog';
import { useTaskLink } from '@/features/tasks/taskLink';
import { TaskFilters } from '@/features/tasks/TaskParts';
import { isFiltered, useUrlFilter } from '@/features/tasks/useUrlFilter';
import {
  useProjectStatuses,
  useStatusActions,
  useMoveTask,
  usePatchTask,
  useProjectTasks,
  BLOCKED_CATEGORIES,
  type BlockedCategory,
  type StatusCategory,
  type Task,
  type TaskStatusOption,
} from '@/features/tasks/tasksApi';
import { useProjectContext } from './ProjectLayout';
import { CardAssignee, CardPriority } from './CardPickers';
import { QuickCreate } from './QuickCreate';
import { describeApiError } from '@/shared/api/client';
import { DeleteColumnDialog, RenameInput, StatusCreator, StatusMenu } from './StatusParts';
import { dotColor } from './statusDot';
import './board.css';
import './boardView.css';

/** Where a new column goes: after the last one of its own category or an earlier one, so not behind Done. */
const FLOW: StatusCategory[] = ['backlog', 'todo', 'in_progress', 'blocked', 'done'];
const orderWithNew = (statuses: TaskStatusOption[], id: string, category: StatusCategory) => {
  const rank = FLOW.indexOf(category);
  const at = statuses.reduce((last, s, i) => (FLOW.indexOf(s.category) <= rank ? i + 1 : last), 0);
  const ids = statuses.map((s) => s.id);
  ids.splice(at, 0, id);
  return ids;
};

const blockedLabel = (c?: BlockedCategory | null) => BLOCKED_CATEGORIES.find((b) => b.value === c)?.label;
const MAX_LABELS = 3;
/** The Done column starts short; the rest is one click away. */
const DONE_SHOWN = 3;

/** Usual labels keep a fixed colour; any other gets one from its name, so it is the same on every card. */
const LABEL_TONES = ['green', 'blue', 'amber', 'violet', 'teal', 'pink'];
const KNOWN_LABELS: Record<string, string> = {
  frontend: 'green',
  backend: 'blue',
  database: 'amber',
  data: 'violet',
  devops: 'teal',
  docs: 'pink',
  documentation: 'pink',
};
const labelTone = (label: string) => {
  const name = label.trim().toLowerCase();
  let hash = 0;
  for (const c of name) hash = (hash * 31 + c.charCodeAt(0)) >>> 0;
  return KNOWN_LABELS[name] ?? LABEL_TONES[hash % LABEL_TONES.length];
};
const UNIT_SHORT = { minutes: 'm', hours: 'h', weeks: 'w' };

const ICONS = {
  comment: <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />,
  clip: <path d="m21 11.5-8.6 8.6a5.5 5.5 0 0 1-7.8-7.8l8.6-8.6a3.7 3.7 0 0 1 5.2 5.2l-8.6 8.6a1.8 1.8 0 0 1-2.6-2.6l7.9-7.9" />,
  date: <path d="M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM16 2v4M8 2v4M3 10h18" />,
  alert: <path d="M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 8v5M12 16.2v.1" />,
  done: <path d="M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 12l3 3 5-6" />,
  plus: <path d="M12 5v14M5 12h14" />,
};
const Icon = ({ name }: { name: keyof typeof ICONS }) => (
  <svg className="kb-ic" viewBox="0 0 24 24" aria-hidden="true">
    {ICONS[name]}
  </svg>
);

const shortDate = (iso: string) => {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', { day: 'numeric', month: 'short' });
};

interface Column {
  id: string;
  name: string;
  category: StatusCategory;
  tasks: Task[];
}

/** Board tab: one column per project status (Backlog-category tasks stay in the Backlog tab). */
export function ProjectBoardPage() {
  const { t: tr } = usePrefs();
  const taskLink = useTaskLink();
  const project = useProjectContext();
  const { filter, applied, setFilter, clear } = useUrlFilter();
  const [composing, setComposing] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [actionError, setActionError] = useState('');
  const [dragFrom, setDragFrom] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState<number | null>(null);
  const [dragTask, setDragTask] = useState<Task | null>(null);
  const [blocking, setBlocking] = useState<{ task: Task; col: Column } | null>(null);
  const { user } = useAuth();
  const isPm = user?.role === 'pm';
  const readOnly = tasksReadOnly(user?.role);
  // Mirrors the backend: a Manager everywhere, and a PM or developer who leads this project.
  const canManageColumns =
    user?.role === 'manager' ||
    ((user?.role === 'pm' || user?.role === 'developer') &&
      !!project.members?.some((m) => m.user_id === user.id && m.project_role === 'project_lead'));
  const [deleting, setDeleting] = useState<Column | null>(null);
  const [openDone, setOpenDone] = useState<string[]>([]);
  const moveTask = useMoveTask();
  // Mirrors the backend: a PM moves any card, a developer only the tasks assigned to them, a Manager none.
  const canMove = (t: Task) => !readOnly && (isPm || t.assignee?.id === user?.id);
  // Dragging a card that is not theirs to move says why, instead of doing nothing.
  const [notice, setNotice] = useState('');
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(''), 6000);
    return () => window.clearTimeout(timer);
  }, [notice]);
  const explainNoMove = (t: Task) =>
    setNotice(
      t.assignee
        ? tr('{key} is assigned to {name}. You can only move tasks assigned to you.', { key: t.key, name: t.assignee.name })
        : tr('{key} has no assignee. You can only move tasks assigned to you.', { key: t.key }),
    );
  const patchTask = usePatchTask();
  const edit = (task: Task, patch: Parameters<typeof patchTask.mutate>[0]['patch']) =>
    patchTask.mutate({ task, patch }, { onError: (e) => setActionError(describeApiError(e, tr('Could not update the task. Try again.'))) });
  const actions = useStatusActions(project.id);
  const { data, isPending, isError, refetch } = useProjectTasks(project.id, applied);
  const { data: statuses } = useProjectStatuses(project.id);

  const { columns } = useMemo(() => {
    const tasks = data?.items ?? [];
    const cols = new Map<string, Column>();
    (statuses ?? [])
      .filter((s) => s.category !== 'backlog')
      .forEach((s) => cols.set(s.id, { id: s.id, name: s.name, category: s.category, tasks: [] }));
    tasks.forEach((t) => {
      const col = cols.get(t.status.id) ?? { id: t.status.id, name: t.status.name, category: t.status.category, tasks: [] };
      col.tasks.push(t);
      cols.set(col.id, col);
    });
    for (const col of cols.values())
      if (col.category === 'done') col.tasks.sort((a, b) => (b.completed_at ?? '').localeCompare(a.completed_at ?? ''));
    return { columns: [...cols.values()] };
  }, [data, statuses]);

  const all = statuses ?? [];
  const taken = (name: string) => all.some((s) => s.name.toLowerCase() === name.toLowerCase());
  const fail = (err: unknown) => setActionError(describeApiError(err, tr('That change could not be saved. Try again.')));

  /**
   * Moves a column to a new place among the visible ones. The project-wide order also holds Backlog statuses,
   * so the reordered columns are written back into the slots the visible columns already occupy.
   */
  const reorder = (from: number, to: number) => {
    if (from === to) return;
    const visible = columns.map((c) => c.id);
    const [moved] = visible.splice(from, 1);
    visible.splice(to, 0, moved);
    const shownIds = new Set(visible);
    let next = 0;
    const ids = all.map((s) => (shownIds.has(s.id) ? visible[next++] : s.id));
    setActionError('');
    actions.reorder.mutate(ids, { onError: fail });
  };
  const move = (index: number, dir: -1 | 1) => reorder(index, index + dir);

  const addColumn = async (name: string, category: StatusCategory) => {
    const created = await actions.create.mutateAsync({ name, category });
    const ids = orderWithNew(all, created.id, category);
    if (ids[ids.length - 1] !== created.id) actions.reorder.mutate(ids, { onError: fail });
  };

  /** Moves a card into a column; a blocked column asks for the reason the backend requires. */
  const moveCard = (task: Task, col: Column) => {
    if (task.status.id === col.id || !canMove(task)) return;
    if (col.category === 'blocked') {
      setBlocking({ task, col });
      return;
    }
    setActionError('');
    moveTask.mutate({ task, statusId: col.id }, { onError: fail });
  };
  const confirmBlocked = (reason: string, category: BlockedCategory) => {
    if (!blocking) return;
    const { task, col } = blocking;
    setBlocking(null);
    setActionError('');
    moveTask.mutate({ task, statusId: col.id, reason, category }, { onError: fail });
  };

  /** Tasks of a deleted column go to the one before it unless another is picked (the next one for the first). */
  const neighbour = (col: Column) => {
    const i = columns.findIndex((c) => c.id === col.id);
    return (columns[i - 1] ?? columns[i + 1] ?? all.find((s) => s.id !== col.id))?.id;
  };
  /** The server counts tasks a filter hides; the board may know of one moved a moment ago. */
  const taskCount = (col: Column) => Math.max(all.find((s) => s.id === col.id)?.task_count ?? 0, col.tasks.length);
  /** Archived tasks are not on the board but still need a destination, so the API gets move_to whenever any exist. */
  const remove = (col: Column, moveTo?: string) => {
    const known = all.find((s) => s.id === col.id);
    const inUse = taskCount(col) + (known?.archived_task_count ?? 0) > 0;
    setDeleting(null);
    setActionError('');
    actions.remove.mutate({ id: col.id, moveTo: inUse ? moveTo : undefined }, { onError: fail });
  };

  if (isPending) return <LoadingState title="Loading board" text="Fetching this project’s tasks." />;
  if (isError) return <ErrorState title="We couldn’t load the board" text="Check your connection and try again." onRetry={() => void refetch()} />;

  const filtered = isFiltered(applied);
  const shown = columns.reduce((n, c) => n + c.tasks.length, 0);
  const done = columns.reduce((n, c) => n + (c.category === 'done' ? c.tasks.length : 0), 0);
  const visibleTasks = (col: Column) =>
    col.category === 'done' && !filtered && !openDone.includes(col.id) ? col.tasks.slice(0, DONE_SHOWN) : col.tasks;
  const doneColumns = all.filter((s) => s.category === 'done').length;
  const today = new Date().toLocaleDateString('sv-SE'); // local yyyy-mm-dd

  return (
    <>
      <TaskFilters filter={filter} onChange={setFilter} onClear={clear} tasks={data.items} combined statuses={statuses}
        trailing={
          <span className="kb-summary">
            {tr(shown === 1 ? '{n} task' : '{n} tasks', { n: shown })} · {tr('{n} done', { n: done })}
          </span>
        }
      />
      {columns.length === 0 && !canManageColumns ? (
        <EmptyState
          title={filtered ? 'No matching tasks' : 'No tasks on the board'}
          text={filtered ? 'Try changing or clearing the filters.' : 'Tasks that are planned for this project will appear here.'}
        />
      ) : (
        <>
          <div className="kanban kb" aria-label={tr('Board')}>
            {columns.map((col, i) => (
              <section
                key={col.id}
                className={`kb-col is-${col.category}${dragOver === i && dragFrom !== i && (dragFrom !== null || dragTask?.status.id !== col.id) ? ' drop' : ''}`}
                style={{ '--kb-dot': dotColor(columns, i) } as CSSProperties}
                aria-label={tr(col.name)}
                onDragOver={(e) => {
                  if (dragFrom === null && !dragTask) return;
                  e.preventDefault();
                  setDragOver(i);
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  if (dragFrom !== null) reorder(dragFrom, i);
                  else if (dragTask) moveCard(dragTask, col);
                  setDragTask(null);
                  setDragFrom(null);
                  setDragOver(null);
                }}
              >
                <div className="kb-head">
                  {renaming === col.id ? (
                    <RenameInput
                      initial={col.name}
                      taken={taken}
                      onCancel={() => setRenaming(null)}
                      onSave={(name) => {
                        setRenaming(null);
                        setActionError('');
                        actions.rename.mutate({ id: col.id, name }, { onError: fail });
                      }}
                    />
                  ) : (
                    <h3
                      className={canManageColumns ? 'can-drag' : undefined}
                      draggable={canManageColumns}
                      title={canManageColumns ? tr('Drag to reorder') : undefined}
                      onDragStart={(e) => {
                        e.dataTransfer.effectAllowed = 'move';
                        e.dataTransfer.setData('text/plain', col.name); // Firefox only starts a drag when data is set
                        const section = e.currentTarget.closest('section');
                        if (section) e.dataTransfer.setDragImage(section, 16, 16);
                        setDragFrom(i);
                      }}
                      onDragEnd={() => {
                        setDragFrom(null);
                        setDragOver(null);
                      }}
                    >
                      <i aria-hidden="true" />
                      <span>{tr(col.name)}</span>
                      <small>{col.tasks.length}</small>
                    </h3>
                  )}
                  {!readOnly && renaming !== col.id && (
                    <button
                      type="button"
                      className="kb-plus"
                      title={tr('Add task')}
                      aria-label={tr('Add a task to {name}', { name: tr(col.name) })}
                      onClick={() => setComposing(col.id)}
                    >
                      <Icon name="plus" />
                    </button>
                  )}
                  {canManageColumns && renaming !== col.id && (
                    <StatusMenu
                      name={tr(col.name)}
                      canMoveLeft={i > 0}
                      canMoveRight={i < columns.length - 1}
                      canDelete={col.category !== 'done' || doneColumns > 1}
                      onRename={() => setRenaming(col.id)}
                      onMove={(dir) => move(i, dir)}
                      onDelete={() => setDeleting(col)}
                    />
                  )}
                </div>
                <ul className="kb-list">
                  {visibleTasks(col).map((t) => {
                    const blocked = col.category === 'blocked' ? blockedLabel(t.blocked_category) : undefined;
                    const overdue = !!t.due_date && t.due_date < today && col.category !== 'done';
                    return (
                      <li key={t.id}>
                        <Link
                          className={canMove(t) ? 'kb-card can-move' : 'kb-card'}
                          {...taskLink(t.id)}
                          aria-label={`${t.key} · ${t.title}`}
                          draggable={!readOnly}
                          onDragStart={(e) => {
                            if (!canMove(t)) {
                              e.preventDefault();
                              explainNoMove(t);
                              return;
                            }
                            setNotice('');
                            e.dataTransfer.effectAllowed = 'move';
                            e.dataTransfer.setData('text/plain', t.key); // Firefox only starts a drag when data is set
                            setDragTask(t);
                          }}
                          onDragEnd={() => {
                            setDragTask(null);
                            setDragOver(null);
                          }}
                        >
                          <span className="kb-top">
                            <span className="kb-key">{t.key}</span>
                            {col.category === 'done' ? (
                              <Icon name="done" />
                            ) : (
                              <CardPriority task={t} editable={canMove(t)} onChange={(priority) => edit(t, { priority })} showLabel />
                            )}
                          </span>
                          <span className="kb-title">{t.title}</span>
                          {(t.labels.length > 0 || t.sprint) && (
                            <span className="kb-labels">
                              {t.labels.slice(0, MAX_LABELS).map((l) => (
                                <span key={l} className={`tone-${labelTone(l)}`}>
                                  {l}
                                </span>
                              ))}
                              {t.labels.length > MAX_LABELS && <span>+{t.labels.length - MAX_LABELS}</span>}
                              {t.sprint && (
                                <span className="kb-tag" title={t.sprint.name}>
                                  {tr('Sprint {n}', { n: t.sprint.number })}
                                </span>
                              )}
                            </span>
                          )}
                          {blocked && (
                            <span className="kb-blocked">
                              <Icon name="alert" />
                              {tr(blocked)}
                            </span>
                          )}
                          <span className="kb-foot">
                            <span className="kb-stats">
                              {!!t.comment_count && (
                                <span title={tr('Comments')}>
                                  <Icon name="comment" />
                                  {t.comment_count}
                                </span>
                              )}
                              {!!t.attachment_count && (
                                <span title={tr('Attachments')}>
                                  <Icon name="clip" />
                                  {t.attachment_count}
                                </span>
                              )}
                              {t.due_date && (
                                <span
                                  className={overdue ? 'late' : undefined}
                                  title={tr(overdue ? 'Overdue {date}' : 'Due {date}', { date: shortDate(t.due_date) })}
                                >
                                  <Icon name="date" />
                                  {shortDate(t.due_date)}
                                </span>
                              )}
                              {t.estimate_value != null && t.estimate_unit && (
                                <span className="kb-est" title={tr('Estimate')}>
                                  {t.estimate_value}
                                  {UNIT_SHORT[t.estimate_unit]}
                                </span>
                              )}
                            </span>
                            <CardAssignee task={t} editable={isPm} onChange={(assignee_id) => edit(t, { assignee_id })} />
                          </span>
                        </Link>
                      </li>
                    );
                  })}
                </ul>
                {composing === col.id ? (
                  <QuickCreate projectId={project.id} statusId={col.id} onClose={() => setComposing(null)} />
                ) : col.category === 'todo' && !readOnly ? (
                  <button type="button" className="kb-add" onClick={() => setComposing(col.id)}>
                    {tr('+ Add task')}
                  </button>
                ) : (
                  col.tasks.length > visibleTasks(col).length && (
                    <button type="button" className="kb-add" onClick={() => setOpenDone((ids) => [...ids, col.id])}>
                      {tr('+ {n} more done', { n: col.tasks.length - DONE_SHOWN })}
                    </button>
                  )
                )}
              </section>
            ))}
            {canManageColumns && <StatusCreator taken={taken} create={addColumn} />}
          </div>
          {deleting && (
            <DeleteColumnDialog
              name={tr(deleting.name)}
              count={taskCount(deleting)}
              targets={all.filter((s) => s.id !== deleting.id)}
              suggested={neighbour(deleting)}
              onDelete={(moveTo) => remove(deleting, moveTo)}
              onClose={() => setDeleting(null)}
            />
          )}
          {blocking && <BlockedDialog taskKey={blocking.task.key} taskTitle={blocking.task.title} onSubmit={confirmBlocked} onClose={() => setBlocking(null)} />}
          {notice && (
            <p className="kb-notice" role="status">
              {notice}
            </p>
          )}
          {actionError && (
            <p className="qc-error" role="alert">
              {actionError}
            </p>
          )}
        </>
      )}
    </>
  );
}
