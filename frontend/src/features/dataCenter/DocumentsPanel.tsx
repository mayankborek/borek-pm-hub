import { useEffect, useRef, useState, type DragEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { createPortal } from 'react-dom';
import { ConfirmDialog } from '@/features/admin/Dialog';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { downloadDocument, useRemoveDocument, type SharedDocument, type Side, type useDocuments } from './dataCenterApi';
import { describeDocumentError } from './describeDocumentError';
import { ROLE, size, when } from './format';
import { markRemoved } from './messagesApi';
import { UploadList } from './UploadList';
import { useUploadQueue } from './useUploadQueue';
import '@/features/admin/adminLegacy.css';
import '@/features/client/clientPortal.css';

/** The files of a drop, without folders (a browser hands those over as unreadable files). */
const droppedFiles = (e: DragEvent) =>
  [...e.dataTransfer.items]
    .filter((item) => item.kind === 'file' && !item.webkitGetAsEntry()?.isDirectory)
    .map((item) => item.getAsFile())
    .filter((file) => file !== null);

interface Props {
  side: Side;
  projectId: string;
  query: ReturnType<typeof useDocuments>;
  search: string;
  onSearch: (q: string) => void;
}

export function DocumentsPanel({ side, projectId, query, search, onSearch }: Props) {
  const { t } = usePrefs();
  const toast = useToast();
  const qc = useQueryClient();
  const queue = useUploadQueue(side, projectId);
  const remove = useRemoveDocument(side, projectId);
  const input = useRef<HTMLInputElement>(null);
  const [typed, setTyped] = useState(search);
  const [over, setOver] = useState(false);
  const [removing, setRemoving] = useState<SharedDocument | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => onSearch(typed.trim()), 300);
    return () => clearTimeout(timer);
  }, [typed, onSearch]);

  const pages = query.data?.pages ?? [];
  const latest = pages.at(-1);
  // A document added meanwhile shifts the pages, so the same one can come back on the next page.
  const documents = [...new Map(pages.flatMap((p) => p.items).map((d) => [d.id, d])).values()];
  const canUpload = !!latest?.can_upload;

  const onDrag = (e: DragEvent) => {
    if (!e.dataTransfer.types.includes('Files')) return;
    e.preventDefault(); // also when uploading is off: otherwise the browser opens the file
    e.dataTransfer.dropEffect = canUpload ? 'copy' : 'none';
    setOver(canUpload);
  };
  const onDrop = (e: DragEvent) => {
    if (!e.dataTransfer.types.includes('Files')) return;
    e.preventDefault();
    setOver(false);
    if (canUpload) queue.add(droppedFiles(e));
  };

  const confirmRemove = () => {
    if (!removing) return;
    remove.mutate(removing.id, {
      onSuccess: () => {
        markRemoved(qc, projectId, removing.id);
        toast.success(t('Document removed'));
      },
      onError: (err) => toast.error(describeDocumentError(err, 'The document could not be removed.')),
      onSettled: () => setRemoving(null),
    });
  };
  const download = (doc: SharedDocument) =>
    downloadDocument(side, projectId, doc).catch((err) => toast.error(describeDocumentError(err, 'The file could not be downloaded.')));

  return (
    <section
      className={over ? 'dmc-card dmc-docs over' : 'dmc-card dmc-docs'}
      aria-labelledby="dmc-docs-title"
      onDragEnter={onDrag}
      onDragOver={onDrag}
      onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node | null) && setOver(false)}
      onDrop={onDrop}
    >
      <header className="dmc-card-head">
        <h3 id="dmc-docs-title">
          {t('Documents')} {latest && <span className="dmc-count">{latest.total}</span>}
        </h3>
        {canUpload && (
          <>
            <input
              ref={input}
              type="file"
              multiple
              hidden
              aria-label={t('Choose documents')}
              onChange={(e) => {
                queue.add([...(e.target.files ?? [])]);
                e.target.value = ''; // so the same file can be chosen again
              }}
            />
            <button type="button" className="dmc-btn" onClick={() => input.current?.click()}>{t('Add documents')}</button>
          </>
        )}
      </header>
      {canUpload && <p className="dmc-hint">{t('Drag files here or choose them. Up to 25 MB per file.')}</p>}
      <UploadList queue={queue} />

      {(documents.length > 0 || search || typed) && (
        <input
          type="search"
          className="dmc-search"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          placeholder={t('Search by file name or person')}
          aria-label={t('Search documents')}
        />
      )}

      {query.isPending && <LoadingState title="Loading documents" />}
      {query.isError && !query.data && <ErrorState title="We couldn’t load the documents" onRetry={() => void query.refetch()} />}
      {query.data && documents.length === 0 && (
        search
          ? <EmptyState title="No documents found" text="Try another file name or person." />
          : <EmptyState title="No documents yet" text="Documents shared on this project appear here." />
      )}
      {documents.length > 0 && (
        <table className="dmc-table" aria-busy={query.isPlaceholderData}>
          <thead>
            <tr>
              <th scope="col">{t('Document')}</th>
              <th scope="col">{t('Added by')}</th>
              <th scope="col">{t('Added')}</th>
              <th scope="col"><span className="dmc-sr">{t('Actions')}</span></th>
            </tr>
          </thead>
          <tbody>
            {documents.map((d) => (
              <tr key={d.id}>
                <td>
                  <b title={d.file_name}>{d.file_name}</b>
                  <small>{size(d.size_bytes)}</small>
                </td>
                <td>
                  {d.uploaded_by.name}
                  <small>{t(ROLE[d.uploaded_by.role])}</small>
                </td>
                <td className="dmc-when"><time dateTime={d.created_at}>{when(d.created_at)}</time></td>
                <td className="dmc-acts">
                  <button type="button" className="dmc-link" aria-label={`${t('Download')}: ${d.file_name}`} onClick={() => void download(d)}>{t('Download')}</button>
                  {d.can_remove && (
                    <button type="button" className="dmc-link" aria-label={`${t('Remove')}: ${d.file_name}`} onClick={() => setRemoving(d)}>{t('Remove')}</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {query.hasNextPage && (
        <div className="dmc-more">
          <span>{t('{n} of {total} documents', { n: documents.length, total: latest?.total ?? 0 })}</span>
          <button type="button" className="dmc-link" disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
            {t(query.isFetchingNextPage ? 'Loading' : 'Load more')}
          </button>
        </div>
      )}

      {removing &&
        createPortal(
          // `.cp` holds the colours and button reset the dialog needs; the staff shells do not have it.
          <div className="cp">
            <ConfirmDialog
              title="Remove document"
              text={t('“{name}” will no longer be available to anyone on this project.', { name: removing.file_name })}
              confirm="Remove"
              busy={remove.isPending}
              onConfirm={confirmRemove}
              onCancel={() => setRemoving(null)}
            />
          </div>,
          document.body,
        )}
    </section>
  );
}
