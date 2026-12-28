import { useProject } from '@/features/projects/projectsApi';
import { useStaffChangeRequests } from '@/features/changeRequests/changeRequestsStaffApi';
import { LockIcon } from '@/features/preProjects/OfferNotes';
import { usePrefs } from '@/shared/prefs/PrefsContext';

/** The phases and milestones of a project made from a Project Offer change only with an approved change request. */
export function useScopeLock(projectId: string) {
  const locked = useProject(projectId).data?.made_from_offer === true;
  const requests = useStaffChangeRequests(locked ? projectId : undefined);
  return { locked, approved: (requests.data?.items ?? []).filter((r) => r.status === 'approved') };
}

/** Says that the offer's fields are locked, and offers the approved requests that unlock them. */
export function ScopeChange({ lock, value, onChange }: { lock: ReturnType<typeof useScopeLock>; value: string; onChange: (id: string) => void }) {
  const { t } = usePrefs();
  if (!lock.locked) return null;
  return (
    <div className="pp-lock ms-scope" role="note">
      <LockIcon />
      <div>
        <p>{t(lock.approved.length ? 'Phases and milestones come from the Project Offer. To change them, pick the approved change request behind the change.' : 'Phases and milestones come from the Project Offer. They can only be changed once a change request is approved.')}</p>
        {lock.approved.length > 0 && (
          <select className="input" aria-label={t('Approved change request')} value={value} onChange={(e) => onChange(e.target.value)}>
            <option value="">{t('Select a change request')}</option>
            {lock.approved.map((r) => <option key={r.id} value={r.id}>{r.code} · {r.title}</option>)}
          </select>
        )}
      </div>
    </div>
  );
}
