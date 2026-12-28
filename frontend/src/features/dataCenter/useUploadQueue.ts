import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError } from '@/shared/api/client';
import { describeDocumentError } from './describeDocumentError';
import { documentsKey, uploadDocument, type Side } from './dataCenterApi';
import { refuseFile } from './format';

export interface QueuedFile {
  id: number;
  file: File;
  status: 'waiting' | 'uploading' | 'done' | 'failed';
  percent: number;
  error?: string;
  /** False when the file itself was refused: sending it again can not work. */
  canRetry?: boolean;
}

const REFUSED_FILE = [413, 415, 422];
let nextId = 1;

function check(file: File): Pick<QueuedFile, 'status' | 'error' | 'canRetry'> {
  const error = refuseFile(file);
  if (error) return { status: 'failed', error, canRetry: false };
  return { status: 'waiting' };
}

/** Sends the chosen files one after another. Each file succeeds or fails on its own; a retry only sends failed ones. */
export function useUploadQueue(side: Side, projectId: string) {
  const qc = useQueryClient();
  const [files, setFiles] = useState<QueuedFile[]>([]);
  const busy = useRef(false);

  useEffect(() => {
    const next = files.find((f) => f.status === 'waiting');
    if (!next || busy.current) return;
    busy.current = true;
    const patch = (change: Partial<QueuedFile>) => setFiles((all) => all.map((f) => (f.id === next.id ? { ...f, ...change } : f)));
    patch({ status: 'uploading', percent: 0, error: undefined });
    uploadDocument(side, projectId, next.file, (percent) => patch({ percent }))
      .then(
        () => {
          void qc.invalidateQueries({ queryKey: documentsKey(projectId) });
          return { status: 'done', percent: 100 } as const;
        },
        (err: unknown) =>
          ({
            status: 'failed',
            error: describeDocumentError(err, 'The document could not be uploaded.'),
            canRetry: !(err instanceof ApiError && REFUSED_FILE.includes(err.status)),
          }) as const,
      )
      .then((result) => {
        busy.current = false;
        patch(result); // renders again, which starts the next file
      });
  }, [files, side, projectId, qc]);

  return {
    files,
    active: files.some((f) => f.status === 'waiting' || f.status === 'uploading'),
    add: (chosen: File[]) => setFiles((all) => [...all, ...chosen.map((file) => ({ id: nextId++, file, percent: 0, ...check(file) }))]),
    retry: (id?: number) =>
      setFiles((all) => all.map((f) => (f.status === 'failed' && f.canRetry && (id === undefined || f.id === id) ? { ...f, status: 'waiting' } : f))),
    clear: () => setFiles([]),
  };
}
