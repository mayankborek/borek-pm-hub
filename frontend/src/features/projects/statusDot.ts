import type { StatusCategory } from '@/features/tasks/tasksApi';

/** Dot colour of a column. Only the category counts, never the name, so any column a team adds gets one. */
const CATEGORY_DOT: Record<StatusCategory, string> = {
  backlog: '#94a3b8',
  todo: '#94a3b8',
  in_progress: '#2f5bff',
  blocked: '#e5484d',
  done: '#0e9f6e',
};
/** Several in-progress columns side by side stay easy to tell apart. */
const PROGRESS_DOTS = ['#2f5bff', '#7c3aed', '#d97706', '#0d9488'];

/** Shared by the Board and the Backlog, so a status has the same colour on both. `columns` is in board order. */
export const dotColor = (columns: { category: StatusCategory }[], i: number) =>
  columns[i].category === 'in_progress'
    ? PROGRESS_DOTS[columns.slice(0, i).filter((c) => c.category === 'in_progress').length % PROGRESS_DOTS.length]
    : CATEGORY_DOT[columns[i].category];
