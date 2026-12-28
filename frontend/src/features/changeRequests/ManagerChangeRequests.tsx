import { useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useProject } from '@/features/projects/projectsApi';
import { ChangeRequestView } from './ProjectChangeRequestPage';

/** A request on its own page, outside the project's tabs, so the project's type is read here. */
function StandaloneRequest({ listPath, canAssess = false }: { listPath: string; canAssess?: boolean }) {
  const { projectId = '' } = useParams();
  const project = useProject(projectId);
  if (project.isError) return <ErrorState title="We couldn’t load the change request" onRetry={() => void project.refetch()} />;
  if (!project.data) return <LoadingState title="Loading change request" />;
  return (
    <ChangeRequestView projectId={projectId} listPath={listPath} clientProject={project.data.type === 'external'} canDecide={false} canAssess={canAssess} standalone />
  );
}

/** Manager › one change request: read and comment only, also when they lead the project. */
export function ManagerChangeRequestPage() {
  return <StandaloneRequest listPath={paths.managerAllChangeRequests} />;
}

/** Account Manager › one change request: they review, assess and send it on their clients' projects, and only read internal ones. */
export function AmChangeRequestPage() {
  return <StandaloneRequest listPath={paths.amAllChangeRequests} canAssess />;
}
