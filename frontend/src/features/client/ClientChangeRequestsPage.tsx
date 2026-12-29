import { useRef, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { ListPager, usePaged } from '@/features/admin/AdminUi';
import { Dialog, Field } from '@/features/admin/Dialog';
import { scheduleText } from '@/features/changeRequests/impact';
import { WorkflowSteps } from '@/features/changeRequests/WorkflowSteps';
import { DatePicker } from '@/features/tasks/DatePicker';
import '@/features/admin/adminLegacy.css';
import '@/features/dashboard/pmList.css';
import '@/features/projects/projectOverview.css';
import '@/features/tasks/taskDetail.css';
import { ApprovalPanel } from './ApprovalPanel';
import { useProjectContext } from './ClientProjectLayout';
import { FilePicker } from './FilePicker';
import { dateTime, initialsOf, longDate, paddedDate } from './format';
import { Icon } from './icons';
import { EmptyCard, ErrorCard, LoadingCard } from './ui';
import {
  downloadAttachment,
  isOpenCr,
  useAddComment,
  useApiProjectId,
  useAttachments,
  useUploadAttachment,
  useChangeRequests,
  useComments,
  useShareableMilestones,
  useSubmitChangeRequest,
  type CrItem,
  type CrStatus,
} from './changeRequestsApi';
import './clientRequests.css';

const STATUS: Record<CrStatus, { label: string; chip: string }> = {
  pending: { label: 'Submitted', chip: '' },
  in_review: { label: 'In review', chip: ' is-in_progress' },
  waiting_for_client: { label: 'Your approval is needed', chip: ' is-warn' },
  approved: { label: 'Accepted', chip: ' is-done' },
  declined: { label: 'Declined', chip: ' is-blocked' },
};
const STATUSES = Object.keys(STATUS) as CrStatus[];
const MAX_FILES = 5;

const isoDay = (stamp: string) => stamp.slice(0, 10);
const size = (bytes: number) =>
  bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

function StatusChip({ status }: { status: CrStatus }) {
  const { t } = usePrefs();
  return <span className={`workdesk-status${STATUS[status].chip}`}><i aria-hidden="true" />{t(STATUS[status].label)}</span>;
}

/** Client Change Requests: raise a request, follow it through review and talk to the team about it. */
export function ClientChangeRequestsPage() {
  const { project } = useProjectContext();
  const real = useApiProjectId(project);
  const list = useChangeRequests(real.id);
  // ?request= opens one request, so notifications and the dashboard can link to it.
  const [params] = useSearchParams();
  const openId = params.get('request');

  if (real.missing) {
    return <EmptyCard title="Change requests are not available" text="This project is not connected to the portal service yet." />;
  }
  if (real.isError || list.isError) return <ErrorCard onRetry={() => (real.isError ? window.location.reload() : void list.refetch())} />;
  if (!list.data || !real.id) return <LoadingCard />;

  const opened = openId ? list.data.items.find((i) => i.id === openId) : undefined;
  if (opened) return <RequestPage key={opened.id} cr={opened} projectId={real.id} back={paths.clientChangeRequests(project.id)} />;
  return <RequestList items={list.data.items} projectId={real.id} missing={!!openId} to={(id) => paths.clientChangeRequest(project.id, id)} />;
}

/** Every request in the shared list card; the ones waiting for the client's approval come first. */
function RequestList({ items, projectId, missing, to }: { items: CrItem[]; projectId: string; missing: boolean; to: (id: string) => string }) {
  const { t, lang } = usePrefs();
  const toast = useToast();
  const [status, setStatus] = useState<CrStatus | ''>('');
  const [q, setQ] = useState('');
  const [composing, setComposing] = useState(false);
  /** Files of the request just sent that could not be uploaded. */
  const [failed, setFailed] = useState<string[]>([]);

  const needle = q.trim().toLowerCase();
  const waits = (cr: CrItem) => Number(cr.status === 'waiting_for_client');
  const shown = items
    .filter((i) => (!status || i.status === status) && (!needle || `${i.code} ${i.title}`.toLowerCase().includes(needle)))
    .sort((a, b) => waits(b) - waits(a));
  const paged = usePaged(shown);
  const { setPage } = paged;

  return (
    <section className="pm-desk pm-list am-desk am-table" aria-labelledby="client-crs-title">
      <div className="pm-tab-head">
        <h2 id="client-crs-title">{t('Change Requests')}</h2>
        <button type="button" className="btn primary" onClick={() => { setFailed([]); setComposing(true); }}>{t('New change request')}</button>
      </div>
      {missing && <p className="crw-error cq-alert" role="alert">{t('Change request not found')}</p>}
      {failed.length > 0 && <p className="crw-error cq-alert" role="alert">{t('These files could not be uploaded: {files}', { files: failed.join(', ') })}</p>}

      <div className="workdesk-list">
        {items.length > 0 && (
          <div className="workdesk-controls">
            <div className="pm-list-tools">
              <label className="workdesk-search">
                <Icon name="search" />
                <input type="search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder={t('Search requests')} aria-label={t('Search requests')} />
              </label>
              <select value={status} aria-label={t('Filter by status')} onChange={(e) => { setStatus(e.target.value as CrStatus | ''); setPage(1); }}>
                <option value="">{t('All statuses')} ({items.length})</option>
                {STATUSES.map((s) => <option key={s} value={s}>{t(STATUS[s].label)} ({items.filter((i) => i.status === s).length})</option>)}
              </select>
            </div>
          </div>
        )}
        {shown.length === 0 ? (
          <div className="workdesk-empty">
            <h3>{t(items.length ? 'No change requests match' : 'No change requests yet')}</h3>
            {items.length > 0 && <button type="button" onClick={() => { setQ(''); setStatus(''); }}>{t('Clear filters')}</button>}
          </div>
        ) : (
          <div className="pm-list-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t('Request')}</th>
                  <th scope="col">{t('Status')}</th>
                  <th scope="col">{t('Submitted')}</th>
                  <th scope="col">{t('Decided')}</th>
                  <td />
                </tr>
              </thead>
              <tbody>
                {paged.shown.map((cr) => (
                  <tr key={cr.id}>
                    <th scope="row">
                      <Link to={to(cr.id)}>{cr.title}</Link>
                      <small><code>{cr.code}</code>{cr.submitted_by}</small>
                    </th>
                    <td><StatusChip status={cr.status} /></td>
                    <td>{paddedDate(lang, isoDay(cr.submitted_at))}</td>
                    <td>{cr.decided_at ? paddedDate(lang, isoDay(cr.decided_at)) : '–'}</td>
                    <td className="go"><Icon name="arrow" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <ListPager paged={paged} label="Showing {from}–{to} of {total} requests" />
      </div>

      {composing && (
        <NewRequest
          projectId={projectId}
          onClose={() => setComposing(false)}
          onSent={(sent) => {
            setComposing(false);
            setFailed(sent.failed);
            toast.success(t('{code} has been received', { code: sent.code }));
          }}
        />
      )}
    </section>
  );
}

function NewRequest({ projectId, onClose, onSent }: { projectId: string; onClose: () => void; onSent: (sent: { code: string; failed: string[] }) => void }) {
  const { t } = usePrefs();
  const milestones = useShareableMilestones(projectId);
  const submit = useSubmitChangeRequest(projectId);
  const [form, setForm] = useState({ title: '', description: '', reason: '', milestone_id: '', requested_date: '' });
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState('');
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  // A ref: the popup keeps the close handler it got when it opened.
  const keep = useRef(false);
  keep.current = submit.isPending || files.length > 0 || Object.values(form).some((v) => v.trim());

  const send = () => {
    if (submit.isPending) return;
    setError('');
    if (!form.title.trim() || !form.description.trim()) return setError(t('Add a title and a description.'));
    if (form.requested_date && !form.milestone_id) return setError(t('Choose the milestone the new date is for.'));
    const draft = {
      title: form.title.trim(),
      description: form.description.trim(),
      ...(form.reason.trim() && { reason: form.reason.trim() }),
      ...(form.milestone_id && { milestone_id: form.milestone_id }),
      ...(form.requested_date && { requested_date: form.requested_date }),
    };
    submit.mutate(
      { draft, files },
      {
        onSuccess: ({ created, failed }) => onSent({ code: created.code, failed }),
        onError: (err) => setError(describeApiError(err, t('Your request could not be sent.'))),
      },
    );
  };

  return (
    // A click beside the popup or Escape does not throw away what was typed; Cancel does.
    <Dialog title="New change request" onClose={() => { if (!keep.current) onClose(); }} onSubmit={send}>
      <div className="cq-form">
        <Field label="Title"><input className="ad-input" value={form.title} onChange={set('title')} maxLength={200} required /></Field>
        <Field label="What would you like to change?"><textarea className="ad-input" value={form.description} onChange={set('description')} rows={4} required /></Field>
        <Field label="Why is it needed? (optional)"><textarea className="ad-input" value={form.reason} onChange={set('reason')} rows={2} /></Field>
        <div className="cq-two">
          <Field label="Milestone (optional)">
            <select className="ad-input" value={form.milestone_id} onChange={set('milestone_id')}>
              <option value="">{t('None')}</option>
              {milestones.data?.map((m) => <option key={m.id} value={m.id}>{m.code} · {m.name}</option>)}
            </select>
          </Field>
          <Field label="New date wanted (optional)">
            <DatePicker
              label="New date wanted (optional)"
              value={form.requested_date || null}
              min={new Date().toISOString().slice(0, 10)}
              error="Pick a date from today onwards."
              onChange={(d) => setForm((f) => ({ ...f, requested_date: d ?? '' }))}
            />
          </Field>
        </div>
        <FilePicker label="Files (optional)" files={files} max={MAX_FILES} disabled={submit.isPending} onChange={setFiles} />
        {error && <p className="crw-error" role="alert">{error}</p>}
      </div>
      <div className="ad-actions">
        <button type="button" className="ad-btn ad-btn--ghost" onClick={onClose} disabled={submit.isPending}>{t('Cancel')}</button>
        <button type="submit" className="ad-btn" disabled={submit.isPending}>{t(submit.isPending ? 'Sending…' : 'Send request')}</button>
      </div>
    </Dialog>
  );
}

/** One request: where it stands, the approval, description, files and conversation beside its details. */
function RequestPage({ cr, projectId, back }: { cr: CrItem; projectId: string; back: string }) {
  const { t, lang } = usePrefs();
  const [problem, setProblem] = useState('');
  const open = isOpenCr(cr.status);
  const waiting = cr.status === 'waiting_for_client';
  const day = (stamp: string) => longDate(lang, isoDay(stamp));
  // While it waits, the assessment is in the approval panel.
  const details: [string, string | null | false][] = [
    ['Submitted', day(cr.submitted_at)],
    ['Submitted by', cr.submitted_by],
    ['In review since', cr.review_started_at && day(cr.review_started_at)],
    ['Decided on', cr.decided_at && dateTime(lang, cr.decided_at)],
    ['Milestone', !waiting && cr.milestone && `${cr.milestone.code} · ${cr.milestone.name}`],
    [cr.sent_to_client_at ? 'Proposed new date' : 'New date requested', !waiting && cr.requested_date && longDate(lang, cr.requested_date)],
    ['Schedule impact', !waiting && (cr.impact_schedule_value === null ? t('Not assessed yet') : scheduleText(t, cr.impact_schedule_value, cr.impact_schedule_unit))],
    ['Scope impact', !open && cr.impact_scope],
    ['Decision note', cr.decision_note],
  ];

  return (
    <section className="dov pm-desk am-desk cq" aria-labelledby="client-cr-title">
      <Link className="cp-back" to={back}>← {t('All requests')}</Link>
      <div className="cq-head">
        <h2 id="client-cr-title">{cr.title}</h2>
        <span className="cq-code">{cr.code}</span>
        <StatusChip status={cr.status} />
      </div>
      {problem && <p className="crw-error cq-alert" role="alert">{problem}</p>}
      <div className="dov-columns">
        <div className="dov-main">
          {waiting && <ApprovalPanel cr={cr} projectId={projectId} onProblem={setProblem} />}
          <section className="dov-card"><WorkflowSteps cr={cr} /></section>
          <section className="dov-card" aria-labelledby="cq-description">
            <div className="dov-card-head"><h2 id="cq-description">{t('Description')}</h2></div>
            <p className="cq-text">{cr.description}</p>
            {cr.reason && <><h3 className="cq-sub">{t('Reason')}</h3><p className="cq-text">{cr.reason}</p></>}
          </section>
          <Files projectId={projectId} crId={cr.id} />
          <Comments projectId={projectId} crId={cr.id} />
        </div>
        <section className="dov-card" aria-labelledby="cq-details">
          <div className="dov-card-head"><h2 id="cq-details">{t('Request details')}</h2></div>
          <dl className="dov-details cq-details">
            {details.map(([label, value]) => value && <div key={label}><dt>{t(label)}</dt><dd>{value}</dd></div>)}
          </dl>
        </section>
      </div>
    </section>
  );
}

function Files({ projectId, crId }: { projectId: string; crId: string }) {
  const { t } = usePrefs();
  const toast = useToast();
  const files = useAttachments(projectId, crId);
  const upload = useUploadAttachment(projectId, crId);

  const add = async (list: File[]) => {
    const failed: string[] = [];
    for (const file of list) {
      try {
        await upload.mutateAsync(file);
      } catch (err) {
        failed.push(`${file.name} (${describeApiError(err, t('The file could not be uploaded.'))})`);
      }
    }
    if (failed.length) toast.error(t('These files could not be uploaded: {files}', { files: failed.join(', ') }));
  };

  return (
    <section className="dov-card" aria-labelledby="cq-files">
      <div className="dov-card-head">
        <h2 id="cq-files">{t('Attachments')}</h2>
        <label className="cq-add">
          <input type="file" multiple disabled={upload.isPending} onChange={(e) => { void add(Array.from(e.target.files ?? [])); e.target.value = ''; }} />
          {t(upload.isPending ? 'Uploading…' : 'Add file')}
        </label>
      </div>
      {files.isError && <p className="crw-error cq-gap" role="alert">{t('The files could not be loaded.')}</p>}
      {files.data?.length === 0 && <p className="cq-gap">{t('No files attached')}</p>}
      {!!files.data?.length && (
        <ul className="cq-files">
          {files.data.map((f) => (
            <li key={f.id}>
              <button type="button" onClick={() => downloadAttachment(projectId, crId, f).catch((err) => toast.error(describeApiError(err, t('The file could not be downloaded.'))))}>{f.name}</button>
              <small>{size(f.size_bytes)} · {f.uploaded_by}</small>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Comments({ projectId, crId }: { projectId: string; crId: string }) {
  const { t, lang } = usePrefs();
  const toast = useToast();
  const comments = useComments(projectId, crId);
  const add = useAddComment(projectId, crId);
  const [reply, setReply] = useState('');

  const send = (e: FormEvent) => {
    e.preventDefault();
    if (!reply.trim() || add.isPending) return;
    add.mutate(reply.trim(), {
      onSuccess: () => setReply(''),
      onError: (err) => toast.error(describeApiError(err, t('Your message could not be sent.'))),
    });
  };

  return (
    <section className="dov-card" aria-labelledby="cq-comments">
      <div className="dov-card-head"><h2 id="cq-comments">{t('Comments')}</h2></div>
      {comments.isError && <p className="crw-error cq-gap" role="alert">{t('The conversation could not be loaded.')}</p>}
      {comments.data?.length === 0 && <p className="cq-gap">{t('No messages yet.')}</p>}
      {!!comments.data?.length && (
        <ul className="cq-thread">
          {comments.data.map((c) => (
            <li key={c.id}>
              <i aria-hidden="true">{initialsOf(c.author)}</i>
              <div>
                <b>{c.author}</b>
                <small>{!c.from_client && `${t('Borek team')} · `}{dateTime(lang, c.created_at)}</small>
                <p>{c.body}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
      <form className="cq-reply" onSubmit={send}>
        <textarea value={reply} onChange={(e) => setReply(e.target.value)} rows={3} placeholder={t('Write a comment…')} aria-label={t('Message')} />
        <button type="submit" className="btn primary" disabled={add.isPending || !reply.trim()}>{t('Send')}</button>
      </form>
    </section>
  );
}
