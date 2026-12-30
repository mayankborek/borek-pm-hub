import { Link, useLocation } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import type { Role } from '@/features/auth/types';
import { useClientProject } from '@/features/client/clientPortalApi';
import { useProject } from '@/features/projects/projectsApi';
import { useTask } from '@/features/tasks/tasksApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import './topbarCrumbs.css';

/** Pages inside a project, by the URL segment after the project id ('' is the project itself). */
const PROJECT_PAGES: Record<string, string> = {
  '': 'Overview',
  board: 'Board',
  list: 'Backlog',
  backlog: 'Backlog',
  edit: 'Edit Project',
  members: 'Members',
  milestones: 'Milestones',
  reports: 'Reports',
  'status-reports': 'Reports',
  offer: 'Project Offer',
  'data-management-center': 'Data Management Center',
  settings: 'Settings',
  'change-requests': 'Change Requests',
  requirements: 'Change Requests',
  contacts: 'Contacts',
  stakeholders: 'Stakeholders',
};

/** All other pages, by the first URL segment. Anything not listed belongs to the role's Dashboard. */
const PAGES: Record<string, string> = {
  'my-work': 'Dashboard',
  'my-tasks': 'My tasks',
  tasks: 'Task List',
  projects: 'Projects',
  'portfolio-health': 'All Projects Status',
  'change-requests': 'Change Requests',
  'pre-projects': 'Pre-Projects',
  team: 'Team',
  profile: 'Profile',
  users: 'Users',
  organisations: 'Client organisations',
  access: 'Access',
};

const PROJECT_PATH: Record<Role, (id: string) => string> = {
  pm: paths.project,
  developer: paths.project,
  admin: paths.project,
  client: paths.clientProject,
  manager: paths.managerProject,
  account_manager: paths.amProject,
};

function Trail({ project, page }: { project?: { id: string; name: string }; page: string }) {
  const { t } = usePrefs();
  const { user } = useAuth();
  return (
    <nav className="topbar-crumbs" aria-label={t('Breadcrumb')}>
      {project && user && (
        <>
          <Link className="topbar-crumb-project" to={PROJECT_PATH[user.role](project.id)} title={project.name}>{project.name}</Link>
          <span aria-hidden="true">/</span>
        </>
      )}
      <span className="topbar-crumb-page" aria-current="page">{t(page)}</span>
    </nav>
  );
}

// The project name comes from the same queries the project pages use, so it is not fetched twice.
function StaffProjectTrail({ id, page }: { id: string; page: string }) {
  return <Trail project={useProject(id).data} page={page} />;
}

function PortalProjectTrail({ id, page }: { id: string; page: string }) {
  return <Trail project={useClientProject(id).project} page={page} />;
}

function TaskTrail({ id }: { id: string }) {
  const { data } = useTask(id);
  return <Trail project={data && { id: data.project_id, name: data.project_name }} page="Task Details" />;
}

/** Quiet "Project / Page" trail on the left of every role's top bar; pages outside a project show just their name. */
export function TopbarCrumbs() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const [area, id, section = ''] = pathname.replace(/^\/(client|manager|account-manager|admin)(?=\/|$)/, '').split('/').filter(Boolean);

  if (area === 'tasks' && id) return id === 'new' ? <Trail page="Create task" /> : <TaskTrail id={id} />;
  if (area === 'projects' && id === 'new') return <Trail page="Create Project" />;
  if (id && (area === 'projects' || area === 'portfolio-health')) {
    const page = area === 'projects' ? PROJECT_PAGES[section] ?? 'Overview' : 'All Projects Status';
    const portal = user?.role === 'client' || user?.role === 'manager' || user?.role === 'account_manager';
    return portal ? <PortalProjectTrail id={id} page={page} /> : <StaffProjectTrail id={id} page={page} />;
  }
  return <Trail page={PAGES[area ?? ''] ?? 'Dashboard'} />;
}
