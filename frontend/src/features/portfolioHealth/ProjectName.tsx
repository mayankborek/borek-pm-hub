import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';

/** Where a project opens for the signed-in role: the Manager's and Account Manager's portal pages, the PM's project page. */
function useProjectPath() {
  const role = useAuth().user?.role;
  return (id: string) =>
    role === 'manager' ? paths.managerProject(id) : role === 'account_manager' ? paths.amProject(id) : paths.project(id);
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
