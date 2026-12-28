import { Link } from 'react-router-dom';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import './dashboardTabs.css';

/** Leads from an open project back to the Dashboard's Projects tab (`to` = the role's project list). */
export function AllProjectsLink({ to }: { to: string }) {
  const { t } = usePrefs();
  return <Link className="all-projects" to={to}>← {t('All projects')}</Link>;
}
