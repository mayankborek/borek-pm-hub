import type { Role } from './types';

/**
 * Managers read tasks but do not change them (Mayank, 14.12.2026): the server answers 403 to every task change
 * (MANAGER_PAUSED_ACTIONS in the backend's permissions.py), so no create, edit, move or delete control is shown.
 */
export const tasksReadOnly = (role?: Role): boolean => role === 'manager';
