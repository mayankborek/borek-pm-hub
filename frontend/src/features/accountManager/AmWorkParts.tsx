import { usePrefs } from '@/shared/prefs/PrefsContext';
import type { WorkPriority } from '@/features/client/types';
import { PRIORITY_COLOR, PRIORITY_LABEL, priorityPath } from './amWork';

export function PriorityMark({ priority, label = true }: { priority: WorkPriority; label?: boolean }) {
  const { t } = usePrefs();
  return (
    <span className="wk-pri" style={{ color: PRIORITY_COLOR[priority] }}>
      <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d={priorityPath(priority)} />
      </svg>
      {label ? t(PRIORITY_LABEL[priority]) : <span className="sr-only">{t(PRIORITY_LABEL[priority])}</span>}
    </span>
  );
}
