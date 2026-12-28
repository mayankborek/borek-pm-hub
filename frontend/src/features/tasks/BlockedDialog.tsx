import { useEffect, useRef, useState } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { BLOCKED_CATEGORIES, type BlockedCategory } from './tasksApi';
import './blockedDialog.css';

interface Props {
  taskKey: string;
  taskTitle: string;
  onSubmit: (reason: string, category: BlockedCategory) => void;
  onClose: () => void;
}

/** Asks why a task is blocked: the reason the backend requires, and its category. */
export function BlockedDialog({ taskKey, taskTitle, onSubmit, onClose }: Props) {
  const { t } = usePrefs();
  const ref = useRef<HTMLDialogElement>(null);
  const reasonRef = useRef<HTMLTextAreaElement>(null);
  const [reason, setReason] = useState('');
  const [category, setCategory] = useState<BlockedCategory>('waiting_on_client');

  useEffect(() => {
    ref.current?.showModal();
    // showModal() focuses the first control; the reason is the one that must be filled in.
    reasonRef.current?.focus();
  }, []);

  return (
    <dialog ref={ref} className="blocked-dialog bd" aria-labelledby="blocked-title" onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (reason.trim()) onSubmit(reason.trim(), category);
        }}
      >
        <header className="bd-head">
          <span className="bd-icon" aria-hidden="true">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><circle cx="12" cy="12" r="9" /><path d="m5.7 5.7 12.6 12.6" /></svg>
          </span>
          <div>
            <h2 id="blocked-title">{t('Why is {key} blocked?', { key: taskKey })}</h2>
            <p>{taskTitle}</p>
          </div>
          <button type="button" className="bd-close" aria-label={t('Close')} onClick={() => ref.current?.close()}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12" /></svg>
          </button>
        </header>
        <fieldset className="bd-cats">
          <legend>{t('Blocked category')}</legend>
          {BLOCKED_CATEGORIES.map((c) => (
            <label key={c.value}>
              <input type="radio" name="blocked-category" value={c.value} checked={category === c.value} onChange={() => setCategory(c.value)} />
              {t(c.label)}
            </label>
          ))}
        </fieldset>
        <label className="bd-reason">
          {t('Blocked reason')}
          <textarea ref={reasonRef} rows={4} required value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t('Why is this blocked?')} />
        </label>
        <div className="blocked-acts">
          <button type="button" className="btn secondary" onClick={() => ref.current?.close()}>{t('Cancel')}</button>
          <button type="submit" className="btn primary" disabled={!reason.trim()}>{t('Mark as blocked')}</button>
        </div>
      </form>
    </dialog>
  );
}
