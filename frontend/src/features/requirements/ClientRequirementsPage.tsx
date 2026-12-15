import { useState, type FormEvent } from 'react';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { longDate } from '@/features/client/format';
import { Badge, EmptyCard, ErrorCard, LoadingCard } from '@/features/client/ui';
import type { Tone } from '@/features/client/labels';
import {
  DECISION_LABEL,
  STATUS,
  useClientRequirements,
  useRespond,
  type ClientRequirement,
  type ClientVersion,
  type Decision,
} from './requirementsApi';
import './requirements.css';

const DECISIONS: Decision[] = ['accepted', 'changes_requested', 'rejected'];
/** What each choice means for the client; accepted and rejected cannot be changed afterwards (server rule). */
const DECISION_HINT: Record<Decision, string> = {
  accepted: 'Final. Later changes go through a change request.',
  changes_requested: 'Your project team will adjust it and send you a new version.',
  rejected: 'Final. The requirement is closed.',
};

/** Client Requirements: review the published version of each requirement and record the answer. */
export function ClientRequirementsPage() {
  const { t } = usePrefs();
  const { project } = useProjectContext();
  const list = useClientRequirements(project.id);

  if (list.isError) return <ErrorCard onRetry={() => void list.refetch()} />;
  if (!list.data) return <LoadingCard />;

  // What waits for an answer comes first; the rest stays in code order.
  const items = [...list.data.items].sort((a, b) => Number(b.awaiting_your_answer) - Number(a.awaiting_your_answer));
  return (
    <section className="cr req" aria-label={t('Requirements')}>
      <div className="cr-head">
        <div>
          <h2>{t('Requirements')}</h2>
          <p className="req-intro">{t('Review each requirement your project team publishes and tell them whether you accept it.')}</p>
        </div>
      </div>
      {items.length === 0 ? (
        <EmptyCard title="No requirements to review" text="Requirements appear here when your Project Manager publishes them for acceptance." />
      ) : (
        <ul className="req-list">
          {items.map((r) => <RequirementCard key={r.id} requirement={r} projectId={project.id} />)}
        </ul>
      )}
    </section>
  );
}

const TONE: Record<string, Tone> = { awaiting_acceptance: 'warning', changes_requested: 'info', accepted: 'success', rejected: 'danger' };

function RequirementCard({ requirement: r, projectId }: { requirement: ClientRequirement; projectId: string }) {
  const { t } = usePrefs();
  const [open, setOpen] = useState(r.awaiting_your_answer);
  return (
    <li className="req-card">
      <button type="button" className="req-summary" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="req-code">{r.code}</span>
        <b>{r.title}</b>
        <Badge tone={TONE[r.status]}>{t(r.awaiting_your_answer ? 'Awaiting your answer' : STATUS[r.status].label)}</Badge>
      </button>
      {open && (
        <div className="req-detail">
          {r.milestone && <p className="req-hint">{t('Milestone')}: {r.milestone.code} · {r.milestone.name}</p>}
          <VersionView version={r.current} />
          {/* A new version starts with an empty form. */}
          {r.awaiting_your_answer && <AnswerForm key={r.current.number} projectId={projectId} requirementId={r.id} version={r.current.number} />}
          {r.history.length > 0 && (
            <>
              <h4>{t('Earlier versions')}</h4>
              <ol className="req-versions">
                {r.history.map((v) => <li key={v.number}><VersionView version={v} /></li>)}
              </ol>
            </>
          )}
        </div>
      )}
    </li>
  );
}

function VersionView({ version: v }: { version: ClientVersion }) {
  const { t, lang } = usePrefs();
  return (
    <>
      <div className="req-vhead">
        <b>{t('Version {n}', { n: v.number })}</b>
        <small>{t('Published {date}', { date: longDate(lang, v.published_at.slice(0, 10)) })}{v.published_by && ` · ${v.published_by}`}</small>
      </div>
      <p className="req-text">{v.description}</p>
      {v.change_note && <p className="req-note">{t('Changed: {note}', { note: v.change_note })}</p>}
      {v.acceptance_criteria.length > 0 && (
        <>
          <h4>{t('Acceptance criteria')}</h4>
          <ul>{v.acceptance_criteria.map((c) => <li key={c}>{c}</li>)}</ul>
        </>
      )}
      {v.response && v.responded_at && (
        <p className="req-answer">
          <b>{t(DECISION_LABEL[v.response])}</b> · {v.responded_by} · {longDate(lang, v.responded_at.slice(0, 10))}
          {v.response_comment && <span className="req-comment">{v.response_comment}</span>}
        </p>
      )}
    </>
  );
}

/** Answers the exact version on screen: the server refuses it if a newer one was published meanwhile. Nothing is chosen at the start, so nobody accepts by accident. */
function AnswerForm({ projectId, requirementId, version }: { projectId: string; requirementId: string; version: number }) {
  const { t } = usePrefs();
  const toast = useToast();
  const respond = useRespond(projectId, requirementId);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [comment, setComment] = useState('');
  const [error, setError] = useState<string>();

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(undefined);
    if (!decision) return setError(t('Choose an answer first.'));
    if (decision !== 'accepted' && !comment.trim()) return setError(t('Say what should change, or why it is rejected.'));
    respond.mutate(
      { version_number: version, decision, ...(comment.trim() && { comment: comment.trim() }) },
      {
        onSuccess: () => toast.success(t('Your answer was sent to your project team')),
        onError: (err) => setError(describeApiError(err, t('Your answer could not be sent.'))),
      },
    );
  };

  return (
    <form className="req-form req-answer-form" onSubmit={submit} noValidate>
      <h4>{t('Your answer')}</h4>
      <fieldset>
        <legend className="req-sr">{t('Decision')}</legend>
        {DECISIONS.map((d) => (
          <label key={d} className="req-radio">
            <input type="radio" name={`decision-${requirementId}`} checked={decision === d} onChange={() => { setDecision(d); setError(undefined); }} />
            {t(d === 'accepted' ? 'Accept' : d === 'rejected' ? 'Reject' : 'Ask for changes')}
          </label>
        ))}
      </fieldset>
      {decision && <p className="req-hint">{t(DECISION_HINT[decision])}</p>}
      <label>
        {t(decision === null || decision === 'accepted' ? 'Comment (optional)' : 'Comment (required)')}
        <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={3} />
      </label>
      {error && <p className="req-error" role="alert">{error}</p>}
      <div className="req-actions">
        <button type="submit" className="cr-btn" disabled={respond.isPending}>{respond.isPending ? t('Sending…') : t('Send answer')}</button>
      </div>
    </form>
  );
}
