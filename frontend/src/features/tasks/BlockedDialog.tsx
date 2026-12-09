import { useEffect, useRef, useState } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { BLOCKED_CATEGORIES, type BlockedCategory } from './tasksApi';

/** Asks why a task is blocked: the reason the backend requires, and its category. */
export function BlockedDialog({ taskKey, onSubmit, onClose }: { taskKey: string; onSubmit: (reason: string, category: BlockedCategory) => void; onClose: () => void }) {
  const { t } = usePrefs();
  const ref = useRef<HTMLDialogElement>(null);
  const [reason, setReason] = useState('');
  const [category, setCategory] = useState<BlockedCategory>('waiting_on_client');

  useEffect(() => {
    ref.current?.showModal();
  }, []);

  return (
    <dialog ref={ref} className="blocked-dialog" aria-labelledby="blocked-title" onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (reason.trim()) onSubmit(reason.trim(), category);
        }}
      >
        <h2 id="blocked-title">{t('Why is {key} blocked?', { key: taskKey })}</h2>
        <label>
          {t('Blocked category')}
          <select value={category} onChange={(e) => setCategory(e.target.value as BlockedCategory)}>
            {BLOCKED_CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>{t(c.label)}</option>
            ))}
          </select>
        </label>
        <label>
          {t('Blocked reason')}
          <textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t('Why is this blocked?')} autoFocus />
        </label>
        <div className="blocked-acts">
          <button type="button" className="btn" onClick={() => ref.current?.close()}>{t('Cancel')}</button>
          <button type="submit" className="btn primary" disabled={!reason.trim()}>{t('Mark as blocked')}</button>
        </div>
      </form>
    </dialog>
  );
}
