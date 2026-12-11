import { useQuery } from '@tanstack/react-query';
import { api } from '@/shared/api/client';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { toWorkItem, type ApiTask } from '@/features/client/staffPortalMapper';
import { ReadOnlyBoard } from '@/features/accountManager/AmBoardPages';

/** The first page of a project's tasks (the API's largest page); the same limit as the other portal screens (FE-63). */
const PAGE_SIZE = 200;

/**
 * Board tab of a Manager's project (Mayank, 11.12.2026): the tasks in one column per status, read only.
 * Managers look at the board; changes stay with the project's lead PM. The Manager portal does not load tasks
 * for every project, so this tab fetches the open project's tasks itself.
 */
export function ManagerBoardPage() {
  const { project } = useProjectContext();
  const query = useQuery({
    queryKey: ['projects', 'board-items', project.id],
    queryFn: async () => {
      const page = await api<{ items: ApiTask[] }>(`/projects/${project.id}/tasks?page_size=${PAGE_SIZE}`);
      return page.items.map(toWorkItem);
    },
  });
  if (query.isError) return <ErrorState title="We couldn’t load the tasks" onRetry={() => void query.refetch()} />;
  if (!query.data) return <LoadingState />;
  return (
    <div style={{ marginTop: 20 }}>
      <ReadOnlyBoard items={query.data} />
    </div>
  );
}
