import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';

/** Where a project opens for the signed-in role: the Manager's and Account Manager's portal pages, the PM's project page. */
function useProjectPath() {
  const role = useAuth().user?.role;
  return (id: string) =>
    role === 'manager' ? paths.managerProject(id) : role === 'account_manager' ? paths.amProject(id) : paths.project(id);
}

/** "Project details" action: opens the project itself for the signed-in role (a button-styled link beside "Health report"). */
export function ProjectLink({ id, className = 'btn secondary ph-act' }: { id: string; className?: string }) {
  const pathFor = useProjectPath();
  const { t } = usePrefs();
  return <Link className={className} to={pathFor(id)}>{t('Project details')}</Link>;
}

/** A project's name on Project Health, linking to that project for the signed-in role (Mayank, 11.12.2026). */
export function ProjectName({ id, name }: { id: string; name: string }) {
  const pathFor = useProjectPath();
  return (
    <Link className="ph-plink" to={pathFor(id)}>
      {name}
    </Link>
  );
}

/** Opens the Project Health report of that project (the six fixed sections). */
export function ReportLink({ id, className = 'btn secondary ph-act' }: { id: string; className?: string }) {
  const role = useAuth().user?.role;
  const { t } = usePrefs();
  const base = role === 'manager' ? paths.managerPortfolioHealth : role === 'account_manager' ? paths.amPortfolioHealth : paths.portfolioHealth;
  return <Link className={className} to={`${base}/${id}`}>{t('Health report')}</Link>;
}
