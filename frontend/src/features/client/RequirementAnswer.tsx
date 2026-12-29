import { useEffect, useRef, useState } from 'react';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { Dialog } from '@/features/admin/Dialog';
import { crErrorCode } from '@/features/changeRequests/describeCrError';
import { useRespond, type ClientRequirement, type Decision } from '@/features/requirements/requirementsApi';
import { longDate } from './format';
import '@/features/admin/adminLegacy.css';
import '@/features/accountManager/amDesk.css';
import '@/features/changeRequests/workflow.css';
import './clientRequests.css';

/** Each answer and what it means; accepted and rejected cannot be changed afterwards (server rule). */
const DECISIONS: [Decision, string, string][] = [
  ['accepted', 'Accept', 'Final. Later changes go through a change request.'],
  ['changes_requested', 'Request changes', 'Your project team will adjust it and send you a new version.'],
  ['rejected', 'Reject', 'Final. The requirement is closed.'],
];
/** The server's refusals after which this version can no longer be answered. */
const TOO_LATE: Record<string, string> = {
  VERSION_NOT_OPEN: 'A newer version was published. Please read it before you answer.',
  NOT_AWAITING_ANSWER: 'This requirement has already been answered.',
};

/**
 * One requirement and the client's answer to exactly the version on screen. Nothing is chosen at the start, so nobody
 * accepts by accident. Render it with the version number as key, so a new version starts with an empty form.
 */
export function RequirementAnswer({ projectId, requirement: r, onClose }: { projectId: string; requirement: ClientRequirement; onClose: () => void }) {
  const { t, lang } = usePrefs();
  const toast = useToast();
  const respond = useRespond(projectId, r.id);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [comment, setComment] = useState('');
  const [error, setError] = useState('');
  const body = useRef<HTMLDivElement>(null);
  // A ref: the popup keeps the close handler it got when it opened.
  const keep = useRef(false);
  keep.current = respond.isPending || !!comment.trim();
  const v = r.current;

  // The popup focuses its first field, which is below the text: start reading at the top.
  useEffect(() => {
    body.current?.closest('.ad-dialog')?.scrollTo(0, 0);
  }, []);

  // Awaited, not `mutate` callbacks: those are dropped when the refreshed list takes this popup off the page.
  const send = async () => {
    if (respond.isPending) return;
    setError('');
    if (!decision) return setError(t('Choose an answer first.'));
    if (decision !== 'accepted' && !comment.trim()) return setError(t('Say what should change, or why it is rejected.'));
    try {
      await respond.mutateAsync({ version_number: v.number, decision, ...(comment.trim() && { comment: comment.trim() }) });
      toast.success(t('Your answer was sent to your project team'));
      onClose();
    } catch (err) {
      const late = TOO_LATE[crErrorCode(err) ?? ''];
      if (!late) return setError(describeApiError(err, t('Your answer could not be sent.')));
      toast.error(t(late));
      onClose();
    }
  };

  return (
    // The wrapper gives the popup the look of the ones inside a project.
    <div className="shell pm" style={{ display: 'contents' }}>
      <div className="am-project">
        <Dialog title={`${r.code} · ${r.title}`} onClose={() => { if (!keep.current) onClose(); }} onSubmit={() => void send()}>
          <div className="cq-form" ref={body}>
            <p className="cq-meta">
              {[t('Version {n}', { n: v.number }), v.published_by, longDate(lang, v.published_at.slice(0, 10)), r.milestone && `${r.milestone.code} ${r.milestone.name}`].filter(Boolean).join(' · ')}
            </p>
            <p className="cq-body">{v.description}</p>
            {v.change_note && <><h3>{t('What changed')}</h3><p className="cq-body">{v.change_note}</p></>}
            {v.acceptance_criteria.length > 0 && (
              <><h3>{t('Acceptance criteria')}</h3><ul className="cq-criteria">{v.acceptance_criteria.map((c) => <li key={c}>{c}</li>)}</ul></>
            )}
            <fieldset className="cq-choices">
              <legend>{t('Your answer')}</legend>
              {DECISIONS.map(([key, label, hint]) => (
                <label key={key}>
                  <input type="radio" name="requirement-answer" checked={decision === key} onChange={() => { setDecision(key); setError(''); }} />
                  <span>{t(label)}<small>{t(hint)}</small></span>
                </label>
              ))}
            </fieldset>
            <label className="ad-field">
              <span>{t(!decision || decision === 'accepted' ? 'Comment (optional)' : 'Comment (required)')}</span>
              <textarea className="ad-input" rows={3} value={comment} onChange={(e) => setComment(e.target.value)} />
            </label>
            {error && <p className="crw-error" role="alert">{error}</p>}
          </div>
          <div className="ad-actions">
            <button type="button" className="ad-btn ad-btn--ghost" onClick={onClose} disabled={respond.isPending}>{t('Cancel')}</button>
            <button type="submit" className="ad-btn" disabled={respond.isPending}>{t(respond.isPending ? 'Sending…' : 'Send answer')}</button>
          </div>
        </Dialog>
      </div>
    </div>
  );
}
