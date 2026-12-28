import { keepPreviousData, useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, applyAuth } from '@/shared/api/client';
import { env } from '@/shared/config/env';
import type { Page } from '@/features/projects/types';

/** Whose route is called: clients have their own, staff share one. */
export type Side = 'client' | 'staff';
export type DataCenterRole = 'client' | 'pm' | 'account_manager' | 'manager';

export interface SharedDocument {
  id: string;
  file_name: string;
  size_bytes: number;
  /** Their role when they added it. */
  uploaded_by: { id: string; name: string; role: DataCenterRole };
  created_at: string;
  can_remove: boolean;
}
export interface DocumentPage extends Page<SharedDocument> {
  /** False on a cancelled or archived project. */
  can_upload: boolean;
}

const PAGE_SIZE = 50;
export const dataCenterPath = (side: Side, projectId: string) => (side === 'client' ? `/client/projects/${projectId}` : `/projects/${projectId}`);
const path = (side: Side, projectId: string) => `${dataCenterPath(side, projectId)}/documents`;
export const documentsKey = (projectId: string) => ['data-center', projectId, 'documents'];

/** Newest first, page by page; `q` searches all documents of the project by file or uploader name. */
export function useDocuments(side: Side, projectId: string, q: string) {
  return useInfiniteQuery({
    queryKey: [...documentsKey(projectId), q],
    initialPageParam: 1,
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams({ page: String(pageParam), page_size: String(PAGE_SIZE) });
      if (q) query.set('q', q);
      return api<DocumentPage>(`${path(side, projectId)}?${query.toString()}`);
    },
    getNextPageParam: (last) => (last.page * last.page_size < last.total ? last.page + 1 : undefined),
    placeholderData: keepPreviousData,
  });
}

export function useRemoveDocument(side: Side, projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<void>(`${path(side, projectId)}/${id}`, { method: 'DELETE' }),
    onSettled: () => qc.invalidateQueries({ queryKey: documentsKey(projectId) }),
  });
}

/** XMLHttpRequest, because fetch does not report upload progress. */
export function postForm<T>(to: string, form: FormData, onProgress: (percent: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${env.apiBaseUrl}${to}`);
    const headers = new Headers({ Accept: 'application/json' });
    applyAuth(headers);
    headers.forEach((value, name) => xhr.setRequestHeader(name, value));
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onload = () => {
      let body: unknown;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* not JSON (a proxy's error page) */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as T);
      else reject(new ApiError(xhr.status, xhr.statusText, body));
    };
    xhr.onerror = () => reject(new Error('network'));
    xhr.send(form);
  });
}

/** One file per request. */
export function uploadDocument(side: Side, projectId: string, file: File, onProgress: (percent: number) => void) {
  const form = new FormData();
  form.append('file', file);
  return postForm<SharedDocument>(path(side, projectId), form, onProgress);
}

export async function downloadDocument(side: Side, projectId: string, doc: Pick<SharedDocument, 'id' | 'file_name'>): Promise<void> {
  const headers = new Headers();
  applyAuth(headers);
  const res = await fetch(`${env.apiBaseUrl}${path(side, projectId)}/${doc.id}/download`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText, await res.json().catch(() => undefined));
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = doc.file_name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
