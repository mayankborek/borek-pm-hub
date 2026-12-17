import { useQuery } from '@tanstack/react-query';
import { api } from '@/shared/api/client';
import type { WorkPriority } from '@/features/client/types';

/** GET /projects/{id}/task-stats: exact task counts worked out by the server (no 200-task page limit). */
export interface TaskStats {
  today: string;
  total: number;
  open: number;
  completed: number;
  /** completed / total, rounded down; null when the project has no tasks. */
  progress_percent: number | null;
  /** Overall project progress, the number the client sees too: milestones reached, else tasks done; null = nothing to measure. */
  overall_progress: number | null;
  /** Open tasks due from today through Sunday of this week. */
  due_this_week: number;
  /** Open tasks past their due date (blocked ones included). */
  overdue: number;
  /** Tasks in a status of the "blocked" category. */
  blocked: number;
  team_members: number;
  team_functions: number;
  next_milestone: { id: string; code: string; name: string; due_date: string } | null;
  /** Every project status in board order, zero counts included. */
  by_status: { status: { id: string; name: string; category: string }; position: number; count: number }[];
  /** Highest to lowest, zero counts included. */
  by_priority: { priority: WorkPriority; count: number }[];
}

const PRIORITY_ORDER: WorkPriority[] = ['highest', 'high', 'medium', 'low', 'lowest'];

/** The figures the Manager and Account Manager Overview pages draw, taken straight from the server's counts. */
export const overviewFigures = (s: TaskStats) => ({
  total: s.total,
  done: s.completed,
  open: s.open,
  percent: s.progress_percent ?? 0,
  overall: s.overall_progress,
  due: s.due_this_week,
  blocked: s.blocked,
  slices: s.by_status.map((b) => ({ name: b.status.name, done: b.status.category === 'done', count: b.count })),
  byPriority: PRIORITY_ORDER.map((key) => ({ key, count: s.by_priority.find((p) => p.priority === key)?.count ?? 0 })),
});

export const taskStatsKey =(projectId: string) => ['projects', 'task-stats', projectId] as const;

export const fetchTaskStats = (projectId: string) => api<TaskStats>(`/projects/${projectId}/task-stats`);

/** Same access as the task list: project members, the client's Account Manager and Managers. */
export const useTaskStats = (projectId: string) =>
  useQuery({
    queryKey: taskStatsKey(projectId),
    queryFn: () => fetchTaskStats(projectId),
    enabled: !!projectId,
  });
