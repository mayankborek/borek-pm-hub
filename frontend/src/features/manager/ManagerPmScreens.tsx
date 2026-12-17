import { Outlet, useParams } from 'react-router-dom';
import { ApiError } from '@/shared/api/client';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useProject } from '@/features/projects/projectsApi';
import '@/features/changeRequests/changeRequests.css';
import '@/features/reports/reports.css';
import '@/features/tasks/tasks.css';
import '@/features/projects/projects.css';
import '@/features/projects/pmSettings.css';
import './manager.css';

/**
 * A Manager works on tasks and reports with the PM screens (Rina, CR 7 follow-up), not copies of them.
 * The PM page styles are scoped to `.shell.pm`, so the Manager shell gives these screens that scope.
 */
export function ManagerPmScope() {
  return (
    <div className="shell pm mgr-pm" style={{ display: 'contents' }}>
      <Outlet />
    </div>
  );
}

/** A project's Backlog, Board and Reports for a Manager: the PM pages read the project from the route context. */
export function ManagerPmProject() {
  const { projectId = '' } = useParams();
  const { data: project, isPending, error, refetch } = useProject(projectId);
  if (isPending) return <LoadingState title="Loading project" text="Fetching project details." />;
  if (error || !project) {
    const missing = error instanceof ApiError && (error.status === 404 || error.status === 403);
    return missing ? (
      <ErrorState title="Project not found" text="It may have been removed, or you may not have access to it." onRetry={undefined} />
    ) : (
      <ErrorState title="We couldn’t load this project" text="Check your connection and try again." onRetry={() => void refetch()} />
    );
  }
  return (
    <div className="shell pm mgr-pm" style={{ display: 'contents' }}>
      <div className="project-page">
        <Outlet context={project} />
      </div>
    </div>
  );
}
