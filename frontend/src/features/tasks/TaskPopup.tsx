import { useCallback, useEffect, useRef } from 'react';
import { Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useStaffPaths } from '@/app/staffPaths';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { TASK_PARAM, type TaskPopupState } from './taskLink';
import { TaskPopupContent } from './TaskPopupContent';
import { useTask } from './tasksApi';
import './taskPopup.css';

/** Anything open inside the popup that Escape should close first. */
const OPEN_LAYERS = '[aria-expanded="true"], .td-mention-list, .lb-menu, .rd-overlay, dialog[open]';

/** Shows the task named by `?task=` over the current page. Rendered once by each staff layout. */
export function TaskPopup() {
  const [params] = useSearchParams();
  const taskId = params.get(TASK_PARAM);
  return taskId ? <Popup taskId={taskId} /> : null;
}

function Popup({ taskId }: { taskId: string }) {
  const { t } = usePrefs();
  const navigate = useNavigate();
  const location = useLocation();
  const overlay = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const pressedOutside = useRef(false);

  const close = useCallback(() => {
    // Leaving a text field saves it, so an edit in progress is not lost.
    (document.activeElement as HTMLElement | null)?.blur();
    if ((location.state as TaskPopupState | null)?.taskPopup) return navigate(-1);
    const params = new URLSearchParams(location.search);
    params.delete(TASK_PARAM);
    navigate({ search: params.toString() }, { replace: true });
  }, [location, navigate]);

  // The page behind is inert while the popup is open. Toasts stay usable: they report failed saves.
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const blocked: Element[] = [];
    for (let el: Element | null = overlay.current; el && el !== document.body; el = el.parentElement) {
      for (const sibling of el.parentElement?.children ?? []) {
        if (sibling === el || sibling.hasAttribute('inert') || sibling.classList.contains('toasts')) continue;
        sibling.setAttribute('inert', '');
        blocked.push(sibling);
      }
    }
    panel.current?.focus();
    return () => {
      blocked.forEach((el) => el.removeAttribute('inert'));
      if (opener?.isConnected) opener.focus();
    };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.isComposing && !overlay.current?.querySelector(OPEN_LAYERS)) close();
    };
    // Capture phase: a dropdown closes itself on the same key press, so look before it does.
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [close]);

  return (
    <div
      ref={overlay}
      className="tp-overlay"
      // Only a full click on the backdrop closes; selecting text and letting go outside does not.
      onMouseDown={(e) => {
        pressedOutside.current = e.target === e.currentTarget;
      }}
      onClick={(e) => {
        if (pressedOutside.current && e.target === e.currentTarget) close();
      }}
    >
      <div ref={panel} className="tp" role="dialog" aria-modal="true" aria-label={t('Task Details')} tabIndex={-1}>
        <TaskPopupContent key={taskId} taskId={taskId} onClose={close} />
      </div>
    </div>
  );
}

/** A direct task URL (shared link, email) opens the task's board with the popup on top. */
export function TaskRedirect() {
  const sp = useStaffPaths();
  const { taskId = '' } = useParams();
  const { data: task, isPending, refetch } = useTask(taskId);
  if (task) return <Navigate to={{ pathname: sp.projectBoard(task.project_id), search: `?${TASK_PARAM}=${task.id}` }} replace />;
  if (isPending) return <LoadingState title="Loading task" />;
  return <ErrorState title="We couldn’t load this task" text="It may not exist, or you may not have access." onRetry={() => void refetch()} />;
}
