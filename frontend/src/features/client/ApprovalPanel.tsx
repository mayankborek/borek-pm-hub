import { useRef, useState } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { ConfirmDialog } from '@/features/admin/Dialog';
import '@/features/admin/adminLegacy.css';
import { crErrorCode, describeCrError } from '@/features/changeRequests/describeCrError';
import { scheduleText } from '@/features/changeRequests/impact';
import '@/features/changeRequests/workflow.css';
import { useDecideRequest, type CrItem } from './changeRequestsApi';
import { longDate } from './format';

/**
 * "Your approval is needed": the assessment as it was sent, and the client's answer to exactly that version.
 * `onProblem` keeps an error on the page, also when the request turns out to be decided and this panel goes away.
 */
export function ApprovalPanel({ cr, projectId, onProblem }: { cr: CrItem; projectId: string; onProblem: (text: string) => void }) {
  const { t, lang } = usePrefs();
  const toast = useToast();
  const decide = useDecideRequest(projectId, cr.id);
  const sending = useRef(false); // a double click arrives before `isPending` is rendered
  const [note, setNote] = useState('');
  const [asking, setAsking] = useState<'approved' | 'declined' | null>(null);
  // The milestone moved after the assessment was sent: only declining is left.
  const [milestoneChanged, setMilestoneChanged] = useState(false);

  const from = cr.assessed_due_date && longDate(lang, cr.assessed_due_date);
  const to = cr.requested_date && longDate(lang, cr.requested_date);
  const approveText =
    cr.milestone && from && to
      ? t('You accept the change as described. The milestone {name} moves from {from} to {to}. This cannot be undone.', { name: cr.milestone.name, from, to })
      : t('You accept the change as described. This cannot be undone.');

  // Awaited, not `mutate` callbacks: those are dropped when the refreshed request takes this panel off the page.
  const answer = async () => {
    if (!asking || sending.current) return;
    sending.current = true;
    onProblem('');
    try {
      await decide.mutateAsync({ version: cr.version, decision: asking, note: note.trim() || undefined });
      toast.success(t(asking === 'approved' ? 'You approved {code}.' : 'You declined {code}.', { code: cr.code }));
    } catch (err) {
      if (crErrorCode(err) === 'MILESTONE_CHANGED') setMilestoneChanged(true);
      onProblem(describeCrError(err, t('Your decision could not be saved. Please try again.')));
    } finally {
      sending.current = false;
      setAsking(null);
    }
  };

  return (
    <section className="crw-panel" aria-labelledby="crw-approval">
      <h3 id="crw-approval">{t('Your approval is needed')}</h3>
      <p>{t('Your Account Manager assessed this change. Please check what it means, then approve or decline it.')}</p>
      <dl className="crw-facts">
        <div><dt>{t('Schedule impact')}</dt><dd>{scheduleText(t, cr.impact_schedule_value ?? 0, cr.impact_schedule_unit)}</dd></div>
        {cr.milestone && <div><dt>{t('Milestone')}</dt><dd>{cr.milestone.code} · {cr.milestone.name}</dd></div>}
        {from && to && <div><dt>{t('Current date')}</dt><dd>{from}</dd></div>}
        {to && <div><dt>{t('Proposed new date')}</dt><dd>{to}</dd></div>}
        {cr.client_requested_date && cr.client_requested_date !== cr.requested_date && (
          <div><dt>{t('Originally requested date')}</dt><dd>{longDate(lang, cr.client_requested_date)}</dd></div>
        )}
        <div className="crw-wide"><dt>{t('What the change means')}</dt><dd>{cr.impact_scope}</dd></div>
      </dl>
      <label>
        {t('Note (optional)')}
        <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder={t('Your project team can read this note.')} />
      </label>
      <div className="crw-actions">
        <button type="button" className="cr-btn" disabled={decide.isPending || milestoneChanged} onClick={() => setAsking('approved')}>{t('Approve')}</button>
        <button type="button" className="cr-ghost" disabled={decide.isPending} onClick={() => setAsking('declined')}>{t('Decline')}</button>
      </div>
      {asking && (
        <ConfirmDialog
          title={asking === 'approved' ? 'Approve this change?' : 'Decline this change?'}
          text={asking === 'approved' ? approveText : 'The change will not be made and the delivery dates stay as they are. This cannot be undone.'}
          confirm={decide.isPending ? 'Sending…' : asking === 'approved' ? 'Approve' : 'Decline'}
          busy={decide.isPending}
          onConfirm={() => void answer()}
          onCancel={() => !decide.isPending && setAsking(null)}
        />
      )}
    </section>
  );
}
