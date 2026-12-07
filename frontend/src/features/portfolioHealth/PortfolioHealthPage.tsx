import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import './portfolioHealth.css';

/**
 * Portfolio Health tab, shared by the PM, Manager and Account Manager shells (each mounts it at its own URL).
 * Only the PM edits: Manager and Account Manager see every section read-only, so sections take `canEdit`
 * from here instead of looking at the role themselves.
 */
export function PortfolioHealthPage() {
  const { user } = useAuth();
  const { t } = usePrefs();
  if (!user) return null;
  const canEdit = user.role === 'pm';

  return (
    <div className="ph" data-can-edit={canEdit}>
      <header className="ph-head">
        <h1 className="ph-title">{t('Portfolio Health')}</h1>
      </header>
    </div>
  );
}
