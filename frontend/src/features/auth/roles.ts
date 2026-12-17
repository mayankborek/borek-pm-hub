import type { Role } from './types';

/**
 * The roles that run a project's tasks and reports with the PM screens: a PM and a Manager (Rina, CR 7
 * follow-up). The backend decides what each one may do; this only picks which controls to show.
 */
export const usesPmScreens = (role?: Role): boolean => role === 'pm' || role === 'manager';
