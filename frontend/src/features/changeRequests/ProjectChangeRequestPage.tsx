import { Link, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill } from '@/shared/ui/Pill';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useProjectContext } from '@/features/projects/ProjectLayout';
import { useStaffChangeRequests } from './changeRequestsStaffApi';
import { ClientProjectRequest } from './ClientProjectRequest';
import { RequestDetail, STATUS } from './ProjectChangeRequestsPage';
import '@/features/requirements/requirements.css';
import './changeRequests.css';

/** One change request on its own page: details, proposed impact, decision and the shared conversation. */
export function ProjectChangeRequestPage() {
  const project = useProjectContext();
  return <ChangeRequestView projectId={project.id} listPath={paths.projectChangeRequests(project.id)} clientProject={project.type === 'external'} />;
}

/** One request for a project; `listPath` is the "All requests" link, so the Manager's shell can reuse it. */
export function ChangeRequestView({
  projectId,
  listPath,
  clientProject,
  canDecide = true,
  canAssess = false,
  standalone = false,
}: {
  projectId: string;
  listPath: string;
  clientProject: boolean;
  /** Internal projects: the project lead's review and decision. */
  canDecide?: boolean;
  /** Client projects: the client's Account Manager. */
  canAssess?: boolean;
  standalone?: boolean;
}) {
  const { requestId } = useParams();
  const { t } = usePrefs();
  const list = useStaffChangeRequests(projectId);

  if (list.isError) return <ErrorState title="We couldn’t load the change request" onRetry={() => void list.refetch()} />;
  if (!list.data) return <LoadingState title="Loading change request" />;
  const cr = list.data.items.find((r) => r.id === requestId);
  if (!cr) return <ErrorState title="Change request not found" text="It may have been removed." />;
  const s = STATUS[cr.status];

  const review = (
    <section className="crq-review" aria-label={t('Change Request review')}>
      <Link className="crq-back" to={listPath}>← {t('All requests')}</Link>
      <h2>{cr.title}</h2>
      <div className="crq-flag">{cr.code} · <Pill tone={s.tone}>{s.label}</Pill></div>
      {clientProject ? (
        <ClientProjectRequest cr={cr} projectId={projectId} canAssess={canAssess} />
      ) : (
        <RequestDetail cr={cr} projectId={projectId} canDecide={canDecide} />
      )}
    </section>
  );
  // Manager and Account Manager: the request opens on its own, without the project's tabs.
  return standalone ? <div className="ph">{review}</div> : review;
}
