import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useStaffPaths } from '@/app/staffPaths';
import { useAuth } from '@/features/auth/AuthContext';
import { ApiError, describeApiError } from '@/shared/api/client';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import {
  downloadAttachment,
  useActivity,
  useAddComment,
  useAttachmentActions,
  useComments,
  useDeleteTask,
  useEditComment,
  useProjectMembers,
  useProjectMilestoneOptions,
  BLOCKED_CATEGORIES,
  type BlockedCategory,
  useAttachments,
  useProjectStatuses,
  useTask,
  useUpdateTask,
  ESTIMATE_UNITS,
  TASK_TYPES,
  TASK_TYPE_LABEL,
  type EstimateUnit,
  type TaskType,
  type TaskPatch,
} from './tasksApi';
import { formatDate } from '@/features/projects/projectUi';
import { RelatedTaskDrawer } from './RelatedTaskDrawer';
import { LINK_KIND, LINK_LABEL, useAddTaskLink, useRemoveTaskLink, useTaskLinks } from './taskLinksApi';
import { AssigneeSelect } from './AssigneeSelect';
import { Avatar } from './TaskParts';
import { DatePicker } from './DatePicker';
import { OptionSelect } from './OptionSelect';
import { PriorityIndicator, PrioritySelect } from './PrioritySelect';
import { StatusSelect } from './StatusSelect';
import { LabelChips, LabelPicker } from './LabelPicker';
import { MentionInput, mentionIdsFor } from './MentionInput';
import './taskDetail.css';

const fileSize = (n: number | null) =>
  n == null ? '' : n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;

const stamp = (iso: string) =>
  new Date(iso).toLocaleString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });

const show = (v: unknown) => (v == null || v === '' ? '—' : Array.isArray(v) ? v.join(', ') || '—' : String(v));

const changeText = (field: string, [from, to]: [unknown, unknown], t: (s: string) => string) =>
  `${t(field.replace(/_/g, ' '))}: ${show(from)} → ${show(to)}`;

function Row({ label, children }: { label: string; children: ReactNode }) {
  const { t } = usePrefs();
  return (
    <div className="tdx-row">
      <label>{t(label)}</label>
      {children}
    </div>
  );
}

/** Opens from the Task List (Figma "PM · Related Task · Added"). Each field saves as it changes via PATCH /tasks/{id}; a rejected save offers Retry or Keep previous. */
export function TaskDetailPage() {
  const sp = useStaffPaths();
  const { t } = usePrefs();
  const { taskId = '' } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { data: task, isPending, isError, refetch } = useTask(taskId);
  const statuses = useProjectStatuses(task?.project_id);
  const toast = useToast();
  const update = useUpdateTask(task);
  const attachments = useAttachments(taskId);
  const files = useAttachmentActions(taskId);
  const comments = useComments(taskId);
  const activity = useActivity(taskId);
  const addComment = useAddComment(taskId);
  const editComment = useEditComment(taskId);
  const members = useProjectMembers(task?.project_id).data ?? [];
  const milestones = useProjectMilestoneOptions(task?.project_id).data ?? [];
  const [comment, setComment] = useState('');
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [tab, setTab] = useState<'all' | 'comments' | 'history'>('all');
  const entries = [
    ...(tab === 'history' ? [] : (comments.data ?? []).map((c) => ({ kind: 'comment' as const, c, at: c.created_at }))),
    ...(tab === 'comments' ? [] : (activity.data?.items ?? []).map((a) => ({ kind: 'audit' as const, a, at: a.created_at }))),
  ].sort((x, y) => (x.at < y.at ? 1 : -1));
  const picker = useRef<HTMLInputElement>(null);
  const descRef = useRef<HTMLTextAreaElement>(null);
  const [fileError, setFileError] = useState('');
  const [drawer, setDrawer] = useState(false);
  const [menu, setMenu] = useState(false);
  const [dropping, setDropping] = useState(false);
  const confirm = useRef<HTMLDialogElement>(null);
  const del = useDeleteTask();
  // The ••• menu closes on any outside click or Escape.
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(false);
    const esc = (e: globalThis.KeyboardEvent) => e.key === 'Escape' && close();
    document.addEventListener('click', close);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('click', close);
      document.removeEventListener('keydown', esc);
    };
  }, [menu]);
  const links = useTaskLinks(taskId);
  const addLink = useAddTaskLink(taskId);
  const removeLink = useRemoveTaskLink(taskId);
  const related = links.data ?? [];
  // Edits not yet accepted by the server: each field saves as soon as it changes (text fields on blur or Enter).
  const [draft, setDraft] = useState<TaskPatch>({});
  // The last save the server rejected, kept so the user can retry it or keep the previous value.
  const [failed, setFailed] = useState<{ changes: TaskPatch; error: unknown } | null>(null);
  // Saves run one after another so each carries the version the previous one returned.
  const queue = useRef<Promise<unknown>>(Promise.resolve());

  if (isPending)
    return (
      <section className="page-body">
        <LoadingState title="Loading task" />
      </section>
    );
  if (isError || !task)
    return (
      <section className="page-body">
        <ErrorState
          title="We couldn’t load this task"
          text="It may not exist, or you may not have access."
          onRetry={() => void refetch()}
        />
      </section>
    );

  const stage = (patch: TaskPatch) => setDraft((d) => ({ ...d, ...patch }));
  const saved: TaskPatch = {
    title: task.title,
    description: task.description,
    priority: task.priority,
    task_type: task.task_type,
    status_id: task.status.id,
    assignee_id: task.assignee?.id ?? null,
    start_date: task.start_date,
    due_date: task.due_date,
    estimate_value: task.estimate_value,
    estimate_unit: task.estimate_unit,
    blocked_reason: task.blocked_reason,
    blocked_category: task.blocked_category,
    labels: task.labels,
    milestone_id: task.milestone_id,
  };
  // Mirrors the backend: only a PM edits task details; a developer changes the status of their own tasks.
  // A Manager reads and comments only: the server answers 403 to every task change, so no edit control is offered.
  const isManager = user?.role === 'manager';
  const isPm = user?.role === 'pm';
  // Delete is a per-project switch an administrator can give a developer; only the server knows it, so the menu is offered and a refusal is shown.
  const canDelete = isPm || user?.role === 'developer';
  // A developer may also move the dates of a task they created for themselves.
  const canSchedule = isPm || (!isManager && task.assignee?.id === user?.id && task.reporter.id === user?.id);
  // What differs from the saved task, for a given set of edits.
  const diff = (edits: TaskPatch) => {
    const out: TaskPatch = {};
    for (const key of Object.keys(edits) as (keyof TaskPatch)[]) {
      // The backend rejects a developer's PATCH that carries PM-only fields, so only status fields are sent for them.
      if (!isPm && key !== 'status_id' && key !== 'blocked_reason' && key !== 'blocked_category' && !(canSchedule && (key === 'start_date' || key === 'due_date'))) continue;
      const next =
        key === 'title' ? edits.title?.trim() : key === 'description' ? edits.description?.trim() || null : key === 'blocked_reason' ? edits.blocked_reason?.trim() || null : edits[key];
      if (JSON.stringify(next) !== JSON.stringify(saved[key])) Object.assign(out, { [key]: next });
    }
    return out;
  };
  const dirty = Object.keys(diff(draft)).length > 0;
  // A blocked status needs a reason (the backend rejects it otherwise).
  const targetStatus = (statuses.data ?? [task.status]).find((s) => s.id === (draft.status_id ?? task.status.id)) ?? task.status;
  const blocking = targetStatus.category === 'blocked';
  const reason = (draft.blocked_reason !== undefined ? draft.blocked_reason : task.blocked_reason) ?? '';
  const title = draft.title !== undefined ? draft.title : task.title;
  // The backend rejects an empty title.
  const missingTitle = isPm && !title.trim();
  const missingReason = blocking && !reason.trim();
  /** Sends the pending edits (plus `extra`, which state has not caught up with yet). Waits while a required field is empty. */
  const commit = (extra: TaskPatch = {}) => {
    const edits = { ...draft, ...extra };
    const changes = diff(edits);
    const nextStatus = (statuses.data ?? [task.status]).find((s) => s.id === (edits.status_id ?? task.status.id)) ?? task.status;
    const nextReason = ((edits.blocked_reason !== undefined ? edits.blocked_reason : task.blocked_reason) ?? '').trim();
    const needsReason = nextStatus.category === 'blocked' && !nextReason;
    const emptyTitle = isPm && !(edits.title ?? task.title).trim();
    if (!Object.keys(changes).length || needsReason || emptyTitle) return;
    // The reason travels with the status change that needs it, even when the task already had one.
    if (nextStatus.category === 'blocked' && changes.status_id && !('blocked_reason' in changes)) changes.blocked_reason = nextReason;
    if (nextStatus.category === 'blocked' && changes.status_id) changes.blocked_category = edits.blocked_category ?? task.blocked_category ?? 'other';
    setFailed(null);
    queue.current = queue.current
      .then(() => update.mutateAsync(changes))
      .then(
        () =>
          // Drop what was saved, but keep anything typed while the request was in flight.
          setDraft((d) => {
            const rest = { ...d };
            for (const key of Object.keys(changes) as (keyof TaskPatch)[]) if (d[key] === edits[key]) delete rest[key];
            return rest;
          }),
        (error) => setFailed({ changes, error }),
      );
  };
  const retry = () => failed && commit();
  /** Drops the rejected edits so the field shows the saved value again. */
  const keepPrevious = () => {
    setDraft((d) => {
      const rest = { ...d };
      for (const key of Object.keys(failed?.changes ?? {}) as (keyof TaskPatch)[]) delete rest[key];
      return rest;
    });
    setFailed(null);
  };
  // Pressing Enter in a single-line field saves it straight away.
  const saveOnEnter = (e: KeyboardEvent<HTMLElement>) => {
    if (e.key !== 'Enter' || e.nativeEvent.isComposing) return;
    e.preventDefault();
    commit();
  };
  const view = {
    description: draft.description !== undefined ? (draft.description ?? '') : (task.description ?? ''),
    priority: draft.priority ?? task.priority,
    task_type: draft.task_type ?? task.task_type,
    status_id: draft.status_id ?? task.status.id,
    assignee_id: draft.assignee_id !== undefined ? draft.assignee_id : (task.assignee?.id ?? null),
    start_date: draft.start_date !== undefined ? draft.start_date : task.start_date,
    due_date: draft.due_date !== undefined ? draft.due_date : task.due_date,
    milestone_id: draft.milestone_id !== undefined ? draft.milestone_id : task.milestone_id,
  };
  const milestone = milestones.find((m) => m.id === task.milestone_id);
  const estimate = {
    value: draft.estimate_value !== undefined ? draft.estimate_value : task.estimate_value,
    unit: draft.estimate_unit !== undefined ? draft.estimate_unit : task.estimate_unit,
  };
  // Toolbar buttons wrap the selected text (or insert the marker) in the description.
  const format = (pre: string, post: string) => {
    const el = descRef.current;
    if (!el || (!pre && !post)) return;
    const { selectionStart: a, selectionEnd: b, value } = el;
    const next = value.slice(0, a) + pre + value.slice(a, b) + post + value.slice(b);
    stage({ description: next });
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(a + pre.length, b + pre.length);
    });
  };
  // Status and priority are the developer's to change only on tasks assigned to them.
  const canStatus = isPm || (!isManager && task.assignee?.id === user?.id);
  const canPriority = canStatus;
  // Choosing a value saves it straight away.
  const edit = (patch: TaskPatch) => {
    stage(patch);
    commit(patch);
  };
  const upload = (picked: File[]) => {
    if (!picked.length) return;
    setFileError('');
    files.upload.mutate(picked, {
      onError: (err) =>
        setFileError(err instanceof ApiError && err.status === 413 ? t('That file is too large (25 MB max).') : describeApiError(err, t('Could not upload the file.'))),
    });
  };
  const conflict = failed?.error instanceof ApiError && failed.error.status === 409;
  // Return to wherever the user came from; fall back to the list/board when the page was opened directly.
  const goBack = () => (window.history.state?.idx > 0 ? navigate(-1) : navigate(isManager ? paths.managerMyTasks : isPm ? sp.projectList(task.project_id) : sp.projectBoard(task.project_id)));

  const fileList = attachments.data ?? [];

  return (
    <section className="page-body task-detail tdx">
      <header className="tdx-header">
      <div className="tdx-top">
        <button type="button" className="tdx-back" onClick={goBack}>
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M13 7H1.5M7 1.5 1.5 7 7 12.5" /></svg>
          {t('Back')}
        </button>
        <span className="tdx-id">{task.key}</span>
        <span className="tdx-link">{t('Project task')}</span>
        <div className="tdx-right">
          <span className="tdx-save-state" role="status" aria-live="polite">
            {update.isPending ? t('Saving…') : failed ? '' : dirty ? t('Unsaved changes') : t('Saved')}
          </span>
          {canDelete && (
            <div className="td-more">
              <button
                type="button"
                className="tdx-more"
                aria-label={t('Task actions')}
                aria-expanded={menu}
                onClick={(e) => {
                  e.stopPropagation();
                  setMenu((m) => !m);
                }}
              >
                •••
              </button>
              {menu && (
                <div className="tdx-menu" role="menu">
                  <button type="button" role="menuitem" onClick={() => confirm.current?.showModal()}>
                    {t('Delete task')}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
      {isPm ? (
        <input
          className="tdx-title"
          aria-label={t('Task title')}
          aria-invalid={missingTitle}
          maxLength={200}
          value={title}
          onChange={(e) => stage({ title: e.target.value })}
          onBlur={() => commit()}
          onKeyDown={saveOnEnter}
        />
      ) : (
        <h2 className="tdx-title">{task.title}</h2>
      )}
      </header>
      {failed && (
        <p className="td-error" role="alert">
          {conflict ? t('Someone else changed this task. The latest version has been loaded; try again.') : describeApiError(failed.error, t('Could not save your change.'))}{' '}
          <button type="button" className="tdx-link" onClick={retry}>
            {t('Retry')}
          </button>{' '}
          <button type="button" className="tdx-link" onClick={keepPrevious}>
            {t('Keep previous')}
          </button>
        </p>
      )}

      <div className="tdx-grid">
        <section className="tdx-card tdx-main">
          <div className="tdx-head">
            <h3>{t('Description')}</h3>
            {isPm && (
              <button type="button" className="tdx-link" onClick={() => descRef.current?.focus()}>
                {t('Edit description')}
              </button>
            )}
          </div>
          <div className="tdx-editor">
            {isPm && (
              <div className="tdx-toolbar" role="toolbar" aria-label={t('Formatting')}>
                {([
                  ['Text ▾', '', '', t('Text')],
                  ['B', '**', '**', t('Bold')],
                  ['I', '_', '_', t('Italic')],
                  ['H2', '## ', '', t('Heading 2')],
                  ['• List', '- ', '', t('Bullet list')],
                  ['1. List', '1. ', '', t('Numbered list')],
                  ['🔗', '[', '](https://)', t('Link')],
                  ['</>', '`', '`', t('Code')],
                  ['@', '@', '', t('Mention')],
                ] as const).map(([label, pre, post, name]) => (
                  <button key={name} type="button" aria-label={name} onMouseDown={(e) => e.preventDefault()} onClick={() => format(pre, post)}>
                    {label}
                  </button>
                ))}
              </div>
            )}
            {isPm ? (
              <textarea
                ref={descRef}
                aria-label={t('Description')}
                placeholder={t('No description added.')}
                value={view.description}
                onChange={(e) => stage({ description: e.target.value })}
                onBlur={() => commit()}
                // Enter saves; Shift+Enter adds a new line.
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    commit();
                  }
                }}
              />
            ) : (
              <p>{view.description || t('No description added.')}</p>
            )}
          </div>
          <hr />

          <h3>{t('Attachments')}</h3>
          <input
            ref={picker}
            type="file"
            accept=".pdf,.doc,.docx,.xls,.xlsx,.csv,.ppt,.pptx,.txt,.md,.rtf,.odt,.ods,.png,.jpg,.jpeg,.gif,.webp,.mp3,.m4a,.wav,.ogg,.opus,.aac,.weba"
            multiple
            hidden
            onChange={(e) => {
              const picked = Array.from(e.target.files ?? []);
              e.target.value = '';
              upload(picked);
            }}
          />
          <button
            type="button"
            className={dropping ? 'tdx-drop on' : 'tdx-drop'}
            disabled={files.upload.isPending}
            onClick={() => picker.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDropping(true);
            }}
            onDragLeave={() => setDropping(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDropping(false);
              upload(Array.from(e.dataTransfer.files));
            }}
          >
            <span className="tdx-up" aria-hidden="true">⇧</span>
            {files.upload.isPending ? t('Uploading…') : <>{t('Drop files here, or')} <span className="tdx-link">{t('browse files')}</span></>}
          </button>
          {fileError && (
            <p className="td-error" role="alert">
              {fileError}
            </p>
          )}
          {fileList.length === 0 && !files.upload.isPending && <p className="tdx-none">{t('No files attached to this task.')}</p>}
          {fileList.map((a) => (
            <div key={a.id} className="td-file">
              {a.kind === 'link' ? (
                <a href={a.url ?? '#'} target="_blank" rel="noreferrer noopener">{a.name}</a>
              ) : (
                <button type="button" className="td-link" onClick={() => downloadAttachment(a).catch(() => setFileError(t('Could not download the file.')))}>
                  {a.name}
                </button>
              )}
              <span>{fileSize(a.size_bytes)}</span>
              {/* The backend only lets the uploader or a PM delete an attachment. */}
              {(isPm || a.uploaded_by.id === user?.id) && (
                <button
                  type="button"
                  className="td-link"
                  aria-label={t('Remove {name}', { name: a.name })}
                  disabled={files.remove.isPending}
                  onClick={() =>
                    files.remove.mutate(a.id, {
                      onError: (e) => setFileError(describeApiError(e, t('Could not remove the file.'))),
                    })
                  }
                >
                  {t('Remove')}
                </button>
              )}
            </div>
          ))}
          <hr />

          <div className="tdx-head">
            <h3 id="td-activity-h">{t('Activity')}</h3>
            <div className="tdx-seg" role="tablist" aria-label={t('Activity')}>
              {(['all', 'comments', 'history'] as const).map((k) => (
                <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? 'on' : undefined} onClick={() => setTab(k)}>
                  {t(k === 'all' ? 'All' : k === 'comments' ? 'Comments' : 'Logs')}
                </button>
              ))}
            </div>
          </div>
          {tab !== 'history' && (
            <form
              className="tdx-comment"
              onSubmit={(e) => {
                e.preventDefault();
                const body = comment.trim();
                if (!body) return;
                addComment.mutate(
                  { body, mention_ids: mentionIdsFor(body, members) },
                  {
                    onSuccess: () => setComment(''),
                    onError: () => toast.error(t('Could not post your comment.')),
                  },
                );
              }}
            >
              <MentionInput projectId={task.project_id} label={t('Comment')} placeholder={t('Type a comment...')} value={comment} onChange={setComment} />
              <button type="button" className="tdx-at" aria-label={t('Mention someone')} onClick={() => setComment((c) => c + '@')}>
                @
              </button>
              <button type="submit" className={comment.trim() ? 'tdx-send on' : 'tdx-send'} aria-label={t('Send')} disabled={!comment.trim() || addComment.isPending}>
                ↑
              </button>
            </form>
          )}
          {entries.length ? (
            <ul className="td-comments td-scroll">
              {entries.map((e) =>
                e.kind === 'comment' ? (
                  <li key={`c-${e.c.id}`} className="td-comment">
                    <Avatar user={e.c.author} round />
                    <div>
                      <strong>{e.c.author.name}</strong> <span>{stamp(e.c.created_at)}</span>
                      {e.c.edited_at && <span title={stamp(e.c.edited_at)}>{t('(edited {time})', { time: stamp(e.c.edited_at) })}</span>}
                      {editing?.id === e.c.id ? (
                        <form
                          className="td-composer"
                          onSubmit={(ev) => {
                            ev.preventDefault();
                            const body = editing.text.trim();
                            if (!body) return;
                            editComment.mutate(
                              { id: editing.id, body, mention_ids: mentionIdsFor(body, members) },
                              { onSuccess: () => setEditing(null), onError: () => toast.error(t('Could not save your comment.')) },
                            );
                          }}
                        >
                          <MentionInput
                            projectId={task.project_id}
                            label={t('Edit comment')}
                            value={editing.text}
                            onChange={(text) => setEditing({ id: editing.id, text })}
                            autoFocus
                          />
                          <button type="submit" className="tdx-btn primary" disabled={!editing.text.trim() || editComment.isPending}>
                            {t('Save')}
                          </button>
                          <button type="button" className="tdx-btn" onClick={() => setEditing(null)}>
                            {t('Cancel')}
                          </button>
                        </form>
                      ) : (
                        <>
                          <p>{e.c.body}</p>
                          {/* Only the author can edit a comment. */}
                          {e.c.author.id === user?.id && (
                            <button type="button" className="td-link" onClick={() => setEditing({ id: e.c.id, text: e.c.body })}>
                              {t('Edit')}
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  </li>
                ) : (
                  <li key={`a-${e.a.id}`} className="td-comment">
                    <Avatar user={e.a.actor} round />
                    <div>
                      <strong>{e.a.actor.name}</strong> <span>{stamp(e.a.created_at)}</span>
                      <p>{t(e.a.action.replace(/_/g, ' '))}</p>
                      {Object.entries(e.a.changes).map(([field, change]) => (
                        <p key={field}>{changeText(field, change, t)}</p>
                      ))}
                    </div>
                  </li>
                ),
              )}
            </ul>
          ) : tab !== 'comments' && activity.isError ? (
            <p className="tdx-sub">{t('Audit log could not be loaded.')}</p>
          ) : (
            !comments.isPending &&
            !activity.isPending && (
              <>
                <h4>{t('Nothing here yet')}</h4>
                <p className="tdx-sub">{t('Comments and task updates will appear here.')}</p>
              </>
            )
          )}
        </section>

        <div>
          <section className="tdx-card tdx-props">
            <h3>{t('Properties')}</h3>
            <div className="tdx-group">
              <h5>{t('ASSIGNMENT')}</h5>
              <Row label="Assignee">
                {isPm ? (
                  <AssigneeSelect projectId={task.project_id} value={view.assignee_id} current={task.assignee} onChange={(assignee_id) => edit({ assignee_id })} />
                ) : (
                  <span className="td-static">{task.assignee?.name || t('Unassigned')}</span>
                )}
              </Row>
              <Row label="Reporter">
                <span className="td-static">{task.reporter.name || '—'}</span>
              </Row>
            </div>
            <div className="tdx-group">
              <h5>{t('TASK INFORMATION')}</h5>
              <Row label="Status">
                {canStatus ? (
                  <StatusSelect
                    value={view.status_id}
                    options={statuses.data ?? [task.status]}
                    // A blocked status waits for its reason, then saves with it.
                    onChange={(status_id) => edit({ status_id })}
                  />
                ) : (
                  <span className="td-static">{t(task.status.name)}</span>
                )}
              </Row>
              {blocking && (
                <Row label="Blocked reason">
                  {canStatus ? (
                    <input
                      aria-label={t('Blocked reason')}
                      aria-invalid={missingReason}
                      placeholder={t('Why is this blocked?')}
                      value={reason}
                      onChange={(e) => stage({ blocked_reason: e.target.value })}
                      onBlur={() => commit()}
                      onKeyDown={saveOnEnter}
                    />
                  ) : (
                    <span className="td-static">{task.blocked_reason || '—'}</span>
                  )}
                </Row>
              )}
              {blocking && (
                <Row label="Blocked category">
                  {canStatus ? (
                    <OptionSelect
                      label="Blocked category"
                      value={(draft.blocked_category !== undefined ? draft.blocked_category : task.blocked_category) ?? 'other'}
                      options={BLOCKED_CATEGORIES.map((c) => ({ value: c.value, label: t(c.label) }))}
                      onChange={(v) => edit({ blocked_category: v as BlockedCategory })}
                    />
                  ) : (
                    <span className="td-static">{t(BLOCKED_CATEGORIES.find((c) => c.value === task.blocked_category)?.label ?? 'Other')}</span>
                  )}
                </Row>
              )}
              <Row label="Priority">
                {canPriority ? (
                  <PrioritySelect value={view.priority} onChange={(priority) => edit({ priority })} />
                ) : (
                  <PriorityIndicator priority={view.priority} />
                )}
              </Row>
              <Row label="Task type">
                {isPm ? (
                  <OptionSelect
                    label="Task type"
                    value={view.task_type}
                    options={TASK_TYPES.map((v) => ({ value: v, label: t(TASK_TYPE_LABEL[v]) }))}
                    onChange={(v) => edit({ task_type: v as TaskType })}
                  />
                ) : (
                  <span className="td-static">{t(TASK_TYPE_LABEL[task.task_type])}</span>
                )}
              </Row>
              <Row label="Labels">
                {isPm ? (
                  <LabelPicker
                    projectId={task.project_id}
                    value={draft.labels ?? task.labels}
                    onChange={(labels) => edit({ labels })}
                    onSubmit={() => commit()}
                  />
                ) : (
                  <LabelChips labels={task.labels} />
                )}
              </Row>
              <Row label="Estimate">
                {isPm ? (
                  <span className="td-estimate">
                    <input
                      type="number"
                      min={1}
                      step={1}
                      aria-label={t('Estimate amount')}
                      value={estimate.value ?? ''}
                      onKeyDown={saveOnEnter}
                      onBlur={() => commit()}
                      onChange={(e) => {
                        const n = Math.floor(Number(e.target.value));
                        // Amount and unit travel together: clearing one clears the other.
                        stage(e.target.value === '' || n < 1 ? { estimate_value: null, estimate_unit: null } : { estimate_value: n, estimate_unit: estimate.unit ?? 'hours' });
                      }}
                    />
                    <select
                      aria-label={t('Estimate unit')}
                      value={estimate.unit ?? 'hours'}
                      disabled={estimate.value == null}
                      onChange={(e) => edit({ estimate_unit: e.target.value as EstimateUnit })}
                    >
                      {ESTIMATE_UNITS.map((u) => (
                        <option key={u} value={u}>
                          {t(u)}
                        </option>
                      ))}
                    </select>
                  </span>
                ) : (
                  <span className="td-static">{task.estimate_value != null ? `${task.estimate_value} ${t(task.estimate_unit ?? '')}` : '—'}</span>
                )}
              </Row>
            </div>
            <div className="tdx-group">
              <h5>{t('SCHEDULE')}</h5>
              <Row label="Start date">
                {canSchedule ? (
                  <DatePicker
                    label="Start date"
                    value={view.start_date}
                    max={view.due_date}
                    hint="Start date must be on or before due date."
                    error="Pick a date on or before the due date."
                    onChange={(start_date) => edit({ start_date })}
                  />
                ) : (
                  <span className="td-static">{view.start_date ? formatDate(view.start_date) : '—'}</span>
                )}
              </Row>
              <Row label="Due date">
                {canSchedule ? (
                  <DatePicker
                    label="Due date"
                    value={view.due_date}
                    min={view.start_date}
                    hint="Due date must be on or after start date."
                    error="Pick a date on or after the start date."
                    onChange={(due_date) => edit({ due_date })}
                  />
                ) : (
                  <span className="td-static">{view.due_date ? formatDate(view.due_date) : '—'}</span>
                )}
              </Row>
            </div>
            <div className="tdx-group">
              <h5>{t('ADDITIONAL')}</h5>
              <Row label="Milestone">
                {isPm ? (
                  <OptionSelect
                    label="Milestone"
                    value={view.milestone_id ?? ''}
                    options={[{ value: '', label: t('None linked') }, ...milestones.map((m) => ({ value: m.id, label: `${m.code} · ${m.name}` }))]}
                    onChange={(v) => edit({ milestone_id: v || null })}
                  />
                ) : (
                  <span className="td-static">{task.milestone_id ? (milestone ? `${milestone.code} · ${milestone.name}` : '…') : t('None linked')}</span>
                )}
              </Row>
            </div>
          </section>

          <section className="tdx-card tdx-related">
            <div className="tdx-head">
              <h3>{t('Related tasks')}</h3>
              {!isManager && (
                <button type="button" className="tdx-link" onClick={() => setDrawer(true)}>
                  {t('Relate task')}
                </button>
              )}
            </div>
            {links.isError && <p className="td-error" role="alert">{t('Related tasks could not be loaded.')}</p>}
            {!links.isError && !links.isPending && related.length === 0 && <p className="tdx-empty">{t('No related tasks yet.')}</p>}
            {related.map((r) => (
              <div key={r.id} className="td-related">
                <Link to={sp.task(r.task.id)}>
                  {r.task.key} · {r.task.title}
                </Link>
                <span>
                  {t(LINK_LABEL[r.kind] ?? r.label)} · {t(r.task.status.name)}
                </span>
                {!isManager && (
                  <button
                    type="button"
                    className="tdx-link"
                    aria-label={t('Remove link to {key}', { key: r.task.key })}
                    disabled={removeLink.isPending}
                    onClick={() => removeLink.mutate(r.id, { onError: (e) => toast.error(describeApiError(e, t('Could not remove the link.'))) })}
                  >
                    {t('Remove')}
                  </button>
                )}
              </div>
            ))}
          </section>
        </div>
      </div>
      <dialog ref={confirm} className="td-dialog" aria-labelledby="td-del-h">
        <h3 id="td-del-h">{t('Delete task?')}</h3>
        <p>
          {t('Delete {key} · {title}?', { key: task.key, title: task.title })}
          <br />
          {t('This action cannot be undone.')}
        </p>
        {del.isError && (
          <p className="td-error" role="alert">
            {describeApiError(del.error, t('Could not delete the task.'))}
          </p>
        )}
        <div className="td-acts">
          <button type="button" className="btn secondary" onClick={() => confirm.current?.close()}>
            {t('Cancel')}
          </button>
          <button
            type="button"
            className="btn td-danger"
            disabled={del.isPending}
            onClick={() => del.mutate(task.id, { onSuccess: () => navigate(isPm ? sp.projectList(task.project_id) : sp.projectBoard(task.project_id), { replace: true }) })}
          >
            {t('Delete task')}
          </button>
        </div>
      </dialog>
      {drawer && (
        <RelatedTaskDrawer
          task={task}
          onClose={() => setDrawer(false)}
          onAdd={(relation, other) =>
            addLink.mutate(
              { kind: LINK_KIND[relation], otherId: other.id },
              { onSuccess: () => setDrawer(false), onError: (e) => toast.error(describeApiError(e, t('Could not add the link.'))) },
            )
          }
          busy={addLink.isPending}
        />
      )}
    </section>
  );
}
