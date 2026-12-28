import { useEffect, useRef, useState, type FormEvent } from 'react';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import type { StatusCategory, TaskStatusOption } from '@/features/tasks/tasksApi';

interface MenuProps {
  name: string;
  canMoveLeft: boolean;
  canMoveRight: boolean;
  canDelete: boolean;
  onRename: () => void;
  onMove: (dir: -1 | 1) => void;
  onDelete: () => void;
}

/** "⋯" trigger and column actions menu. Only for people who may manage the project's columns. */
export function StatusMenu({ name, canMoveLeft, canMoveRight, canDelete, onRename, onMove, onDelete }: MenuProps) {
  const { t } = usePrefs();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', away);
      document.removeEventListener('keydown', esc);
    };
  }, [open]);

  const run = (fn: () => void) => () => {
    setOpen(false);
    fn();
  };

  return (
    <div className="smenu" ref={ref}>
      <button type="button" className="smenu-trigger" aria-label={t('Actions for {name}', { name })} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        ⋯
      </button>
      {open && (
        <div className="smenu-list" role="menu" aria-label={t('Column actions')}>
          <button type="button" role="menuitem" onClick={run(onRename)}>
            {t('Rename column')}
          </button>
          <button type="button" role="menuitem" disabled={!canMoveLeft} onClick={run(() => onMove(-1))}>
            {t('Move left')}
          </button>
          <button type="button" role="menuitem" disabled={!canMoveRight} onClick={run(() => onMove(1))}>
            {t('Move right')}
          </button>
          <hr />
          <button type="button" role="menuitem" className="danger" disabled={!canDelete} title={canDelete ? undefined : t('A project needs at least one Done column')} onClick={run(onDelete)}>
            {t('Delete column')}
          </button>
        </div>
      )}
    </div>
  );
}

/** Inline rename of a column heading. Enter saves, Escape cancels. */
export function RenameInput({
  initial,
  taken,
  onSave,
  onCancel,
}: {
  initial: string;
  taken: (name: string) => boolean;
  onSave: (name: string) => void;
  onCancel: () => void;
}) {
  const { t } = usePrefs();
  const [value, setValue] = useState(initial);
  const name = value.trim();
  const clash = name.toLowerCase() !== initial.toLowerCase() && taken(name);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!name || clash) return;
    if (name === initial) onCancel();
    else onSave(name);
  };
  return (
    <form className="rename" onSubmit={submit}>
      <input
        autoFocus
        aria-label={t('Column name')}
        aria-invalid={clash}
        maxLength={50}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => e.key === 'Escape' && onCancel()}
        onBlur={onCancel}
      />
      {clash && <span className="rename-err">{t('That column already exists.')}</span>}
    </form>
  );
}

type CreatorState = 'closed' | 'open' | 'saving' | 'success';

/** What a column means for progress, reports and "overdue", whatever its name is. */
const CATEGORY_CHOICES: { value: StatusCategory; label: string }[] = [
  { value: 'todo', label: 'To do' },
  { value: 'in_progress', label: 'In progress' },
  { value: 'blocked', label: 'Blocked' },
  { value: 'done', label: 'Done' },
];

/** Confirms deleting a column and asks where its tasks go. */
export function DeleteColumnDialog({
  name,
  count,
  targets,
  suggested,
  onDelete,
  onClose,
}: {
  name: string;
  count: number;
  targets: TaskStatusOption[];
  suggested?: string;
  onDelete: (moveTo?: string) => void;
  onClose: () => void;
}) {
  const { t } = usePrefs();
  const ref = useRef<HTMLDialogElement>(null);
  const [target, setTarget] = useState(suggested);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog ref={ref} className="blocked-dialog" aria-labelledby="delete-column-title" onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onDelete(target);
        }}
      >
        <h2 id="delete-column-title">{t('Delete “{name}”?', { name })}</h2>
        {count > 0 ? (
          <label>
            {t(count === 1 ? 'Move its {n} task to' : 'Move its {n} tasks to', { n: count })}
            <select value={target} onChange={(e) => setTarget(e.target.value)}>
              {targets.map((s) => (
                <option key={s.id} value={s.id}>
                  {t(s.name)}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <p className="kb-dialog-note">{t('This column has no tasks on the board.')}</p>
        )}
        <div className="blocked-acts">
          <button type="button" className="btn secondary" onClick={() => ref.current?.close()}>
            {t('Cancel')}
          </button>
          <button type="submit" className="btn primary">
            {t('Delete column')}
          </button>
        </div>
      </form>
    </dialog>
  );
}

/** "+ Add column" button and inline creator. */
export function StatusCreator({
  taken,
  create,
}: {
  taken: (name: string) => boolean;
  create: (name: string, category: StatusCategory) => Promise<unknown>;
}) {
  const { t } = usePrefs();
  const [state, setState] = useState<CreatorState>('closed');
  const [name, setName] = useState('');
  const [category, setCategory] = useState<StatusCategory>('in_progress');
  const [added, setAdded] = useState('');
  const [error, setError] = useState('');
  const timer = useRef<number>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const close = () => {
    setState('closed');
    setName('');
    setError('');
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return setError(t('Enter a column name.'));
    if (taken(trimmed)) return setError(t('That column already exists.'));
    setError('');
    setState('saving');
    try {
      await create(trimmed, category);
      setAdded(trimmed);
      setName('');
      setState('success');
      timer.current = window.setTimeout(() => setState('closed'), 2500);
    } catch (err) {
      setError(describeApiError(err, t('Could not add the column. Try again.')));
      setState('open');
    }
  };

  if (state === 'closed')
    return (
      <button type="button" className="screator-btn" onClick={() => setState('open')}>
        {t('+ Add column')}
      </button>
    );
  if (state === 'success')
    return (
      <button type="button" className="screator success" onClick={close}>
        <strong>{t('{name} added', { name: added })}</strong>
        <span>{t('Your new column is ready.')}</span>
      </button>
    );

  const saving = state === 'saving';
  return (
    <form className="screator" onSubmit={(e) => void submit(e)} onKeyDown={(e) => e.key === 'Escape' && !saving && close()}>
      <strong>{t(saving ? 'Adding column…' : 'Add column')}</strong>
      <input
        autoFocus
        placeholder={t('e.g. Code review')}
        aria-label={t('Column name')}
        aria-invalid={!!error}
        maxLength={50}
        disabled={saving}
        value={name}
        onChange={(e) => {
          setName(e.target.value);
          setError('');
        }}
      />
      {error && (
        <span className="screator-err" role="alert">
          {error}
        </span>
      )}
      <label className="screator-kind">
        {t('Counts as')}
        <select value={category} disabled={saving} onChange={(e) => setCategory(e.target.value as StatusCategory)}>
          {CATEGORY_CHOICES.map((c) => (
            <option key={c.value} value={c.value}>
              {t(c.label)}
            </option>
          ))}
        </select>
      </label>
      <span className="screator-hint">{t('Used for progress and reports.')}</span>
      {!saving && (
        <div className="screator-actions">
          <button type="button" className="cancel" onClick={close}>
            {t('Cancel')}
          </button>
          <button type="submit" className="primary">
            {t('Add column')}
          </button>
        </div>
      )}
    </form>
  );
}
