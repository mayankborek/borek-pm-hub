import { useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { ChangeRequestsView } from './ProjectChangeRequestsPage';
import { ChangeRequestView } from './ProjectChangeRequestPage';

/** Manager › project › Change requests: the same queue the Project Manager works from. */
export function ManagerChangeRequestsPage() {
  const { projectId = '' } = useParams();
  return <ChangeRequestsView projectId={projectId} requestPath={paths.managerChangeRequest} />;
}

export function ManagerChangeRequestPage() {
  const { projectId = '' } = useParams();
  // Read and comment only, like the Account Manager: assessing and deciding stay with the project lead.
  return <ChangeRequestView projectId={projectId} listPath={paths.managerAllChangeRequests} canDecide={false} standalone />;
}

/** Account Manager › one change request (FE-61): read it and talk to the client; assessing and deciding stay with the PM. */
export function AmChangeRequestPage() {
  const { projectId = '' } = useParams();
  return <ChangeRequestView projectId={projectId} listPath={paths.amAllChangeRequests} canDecide={false} standalone />;
}
