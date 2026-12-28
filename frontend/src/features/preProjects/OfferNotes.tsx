import { usePrefs } from '@/shared/prefs/PrefsContext';
import './preProjects.css';

export const LockIcon = () => (
  <svg className="pp-icon" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5">
    <rect x="3" y="7" width="10" height="7" rx="1" />
    <path d="M5 7V5a3 3 0 0 1 6 0v2" />
  </svg>
);

/** The warning wherever a Pre-Project or client project has no offer. */
export function OfferMissing() {
  const { t } = usePrefs();
  return (
    <span className="pp-missing">
      <svg className="pp-icon" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round">
        <path d="M8 2 1.5 13.5h13zM8 6.5v3.5M8 11.5v.6" />
      </svg>
      {t('Project Offer missing')}
    </span>
  );
}
