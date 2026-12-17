import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';

/**
 * URLs of the PM task, backlog, board and report screens. A Manager uses the very same screens as a PM
 * (Rina, CR 7 follow-up) but inside the Manager shell, so their links stay under /manager.
 */
export function useStaffPaths() {
  const role = useAuth().user?.role;
  if (role === 'manager') {
    return {
      projects: paths.managerProjects,
      project: paths.managerProject,
      projectList: paths.managerBacklog,
      projectBoard: paths.managerBoard,
      projectReports: paths.managerReports,
      projectReport: paths.managerReport,
      task: paths.managerTask,
      taskNew: paths.managerTaskNew,
    };
  }
  return {
    projects: paths.projects,
    project: paths.project,
    projectList: paths.projectList,
    projectBoard: paths.projectBoard,
    projectReports: paths.projectReports,
    projectReport: paths.projectReport,
    task: paths.task,
    taskNew: paths.taskNew,
  };
}
