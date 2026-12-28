import { usePrefs } from '@/shared/prefs/PrefsContext';
import type { useUploadQueue } from './useUploadQueue';

/** What happened to each file of the upload: progress, success, or the reason it failed with a retry. */
export function UploadList({ queue }: { queue: ReturnType<typeof useUploadQueue> }) {
  const { t } = usePrefs();
  const { files, active } = queue;
  if (files.length === 0) return null;
  const done = files.filter((f) => f.status === 'done').length;
  const failed = files.filter((f) => f.status === 'failed').length;
  const retryable = files.filter((f) => f.status === 'failed' && f.canRetry).length;
  const summary = [
    active && t('Uploading {n} of {total}', { n: Math.min(done + failed + 1, files.length), total: files.length }),
    !active && done > 0 && t('{n} uploaded', { n: done }),
    failed > 0 && t('{n} failed', { n: failed }),
  ].filter(Boolean);

  return (
    <div className="dmc-uploads">
      <div className="dmc-uploads-head">
        <strong role="status">{summary.join(' · ')}</strong>
        {!active && retryable > 1 && (
          <button type="button" className="dmc-link" onClick={() => queue.retry()}>{t('Retry failed files')}</button>
        )}
        {!active && <button type="button" className="dmc-link" onClick={queue.clear}>{t('Dismiss')}</button>}
      </div>
      <ul>
        {files.map((f) => (
          <li key={f.id} className={`dmc-up ${f.status}`}>
            <span className="dmc-up-name" title={f.file.name}>{f.file.name}</span>
            <span className="dmc-up-state">
              {f.status === 'waiting' && t('Waiting')}
              {f.status === 'uploading' && `${f.percent} %`}
              {f.status === 'done' && `✓ ${t('Uploaded')}`}
              {f.status === 'failed' && f.canRetry && (
                <button type="button" className="dmc-link" aria-label={`${t('Try again')}: ${f.file.name}`} onClick={() => queue.retry(f.id)}>{t('Try again')}</button>
              )}
              {f.status === 'failed' && !f.canRetry && t('Not uploaded')}
            </span>
            {f.status === 'uploading' && <progress max={100} value={f.percent} aria-label={f.file.name} />}
            {f.error && f.status === 'failed' && <span className="dmc-up-error">{t(f.error)}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}
