import { usePrefs } from '@/shared/prefs/PrefsContext';
import type { CrStatus } from '@/features/client/changeRequestsApi';
import './workflow.css';

const STEPS = ['Request submitted', 'Account Manager assessment', 'Client approval', 'Project Manager planning'];
/** The step each status stands on; everything before it is done. */
const CURRENT: Record<CrStatus, number> = { pending: 0, in_review: 1, waiting_for_client: 2, declined: 2, approved: 3 };

/** The four steps of a change request on a client project, with the current one highlighted. Not for internal projects. */
export function WorkflowSteps({ cr }: { cr: { status: CrStatus; sent_to_client_at: string | null } }) {
  const { t } = usePrefs();
  const current = CURRENT[cr.status];
  // Decided before client approval existed: the project team recorded the decision.
  const byTeam = (cr.status === 'approved' || cr.status === 'declined') && !cr.sent_to_client_at;
  const note = (i: number) => {
    if (i === 2 && cr.status === 'declined') return byTeam ? 'Declined' : 'Declined by the client';
    if (i === 2 && byTeam) return 'Recorded by the project team';
    if (i === 3 && cr.status === 'approved') return 'Ready for planning';
    if (i < current) return 'Completed';
    return i === current ? 'Current step' : cr.status === 'declined' ? 'Not started' : 'Upcoming';
  };
  return (
    <ol className="crw-steps" aria-label={t('Progress of the request')}>
      {STEPS.map((label, i) => {
        const state = i < current ? 'done' : i > current ? 'todo' : cr.status === 'declined' ? 'declined' : 'current';
        return (
          <li key={label} className={`crw-${state}`} aria-current={state === 'current' ? 'step' : undefined}>
            <i aria-hidden="true">{state === 'done' ? '✓' : state === 'declined' ? '×' : i + 1}</i>
            <span>
              <b>{t(label)}</b>
              <small>{t(note(i))}</small>
            </span>
          </li>
        );
      })}
    </ol>
  );
}
