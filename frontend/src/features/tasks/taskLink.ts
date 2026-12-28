import { useLocation } from 'react-router-dom';

/** The URL parameter that opens a task's popup over any staff page. */
export const TASK_PARAM = 'task';

/** Set on history entries created by opening a popup, so closing it can step back to the page underneath. */
export interface TaskPopupState {
  taskPopup?: boolean;
}

/** `<Link>` props that open a task as a popup over the current page, keeping its filters: `<Link {...taskLink(id)}>`. */
export function useTaskLink() {
  const { search, state } = useLocation();
  return (taskId: string) => {
    const params = new URLSearchParams(search);
    // From one task to a related one: swap the popup instead of stacking history entries.
    const replace = params.has(TASK_PARAM);
    params.set(TASK_PARAM, taskId);
    return { to: { search: `?${params}` }, replace, state: replace ? (state as TaskPopupState | null) : { taskPopup: true } };
  };
}

/** The same for a ready-made URL (notifications): task URLs open as a popup, anything else is a normal link. */
export function useInPlaceLink() {
  const taskLink = useTaskLink();
  return (to: string) => {
    const id = /^(?:\/manager)?\/tasks\/([^/?]+)$/.exec(to)?.[1];
    return id && id !== 'new' ? taskLink(id) : { to };
  };
}
