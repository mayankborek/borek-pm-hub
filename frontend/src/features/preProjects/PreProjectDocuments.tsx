import { useRef } from 'react';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { downloadPreProjectDocument, usePreProjectDocuments, useUploadPreProjectDocument } from './preProjectsApi';
import './preProjects.css';

const day = (iso: string) => new Date(iso).toLocaleDateString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
const size = (bytes: number) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`);

/** Documents on a Pre-Project: everyone who sees the record lists and downloads; the server allows upload only to the Manager and the record's PM (`can_upload`). */
export function PreProjectDocuments({ recordId }: { recordId: string }) {
  const { t } = usePrefs();
  const toast = useToast();
  const query = usePreProjectDocuments(recordId);
  const upload = useUploadPreProjectDocument(recordId);
  const input = useRef<HTMLInputElement>(null);

  const pick = (file: File | undefined) => {
    if (!file || upload.isPending) return;
    upload.mutate(file, {
      onSuccess: () => toast.success(t('Document uploaded')),
      onError: (err) => toast.error(describeApiError(err, t('The document could not be uploaded.'))),
    });
    if (input.current) input.current.value = '';
  };

  // Not for this person: no panel instead of an error.
  if ((query.error as { status?: number } | null)?.status === 403) return null;
  return (
    <section className="pp-card pp-docs" aria-label={t('Documents')}>
      <header className="pp-card-head">
        <h3>{t('Documents')}</h3>
        {query.data?.can_upload && (
          <>
            <input ref={input} type="file" hidden aria-label={t('Choose a document')} onChange={(e) => pick(e.target.files?.[0])} />
            <button type="button" className="btn secondary" disabled={upload.isPending} onClick={() => input.current?.click()}>
              {upload.isPending ? t('Uploading…') : t('Upload document')}
            </button>
          </>
        )}
      </header>
      {query.isLoading && <LoadingState title="Loading documents" />}
      {query.isError && <ErrorState title="We couldn’t load the documents" onRetry={() => void query.refetch()} />}
      {query.data && query.data.items.length === 0 && <EmptyState title="No documents yet" text={t('Documents added to this Pre-Project appear here.')} />}
      {query.data && query.data.items.length > 0 && (
        <ul className="pp-doclist">
          {query.data.items.map((d) => (
            <li key={d.id}>
              <span title={d.file_name}>{d.file_name}</span>
              <span className="pp-muted">{size(d.size_bytes)} · {day(d.created_at)}{d.uploaded_by ? ` · ${d.uploaded_by.name}` : ''}</span>
              <button type="button" className="pp-link" onClick={() => downloadPreProjectDocument(recordId, d).catch((e) => toast.error(describeApiError(e, t('The file could not be downloaded.'))))}>{t('Download')}</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
