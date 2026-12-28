import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { api, ApiError } from '@/shared/api/client';
import { dataCenterPath, documentsKey, postForm, type DataCenterRole, type Side } from './dataCenterApi';

export interface MessageAttachment {
  document_id: string;
  file_name: string;
  size_bytes: number;
  /** The document was removed later: the message stays, the file can not be downloaded. */
  removed: boolean;
}
export interface ProjectMessage {
  id: string;
  body: string;
  sender: { id: string; name: string; role: DataCenterRole };
  attachments: MessageAttachment[];
  created_at: string;
}
export interface Conversation {
  /** Oldest first. */
  items: ProjectMessage[];
  has_older: boolean;
  /** False on a cancelled or archived project. */
  can_send: boolean;
}

const POLL_MS = 10_000;
const messagesKey = (projectId: string) => ['data-center', projectId, 'messages'];
const path = (side: Side, projectId: string) => `${dataCenterPath(side, projectId)}/messages`;

/** The newest page put in place of what it covers; older messages already loaded stay in front of it. */
export function withNewest(known: Conversation | undefined, page: Conversation): Conversation {
  if (!known || !page.has_older) return page;
  const from = known.items.findIndex((m) => page.items.some((p) => p.id === m.id));
  // Nothing in common: more than a page arrived meanwhile. Start again from the newest, without a gap.
  if (from < 0) return page;
  return { ...page, items: [...known.items.slice(0, from), ...page.items], has_older: from > 0 ? known.has_older : page.has_older };
}

/**
 * The conversation, asked for again every few seconds while the page is open and visible. TanStack Query
 * pauses this in a hidden tab, stops it when the page closes and never runs two at once; the project is
 * part of the key and a request for a page that is gone is cancelled, so an answer can not land in another project.
 */
export function useMessages(side: Side, projectId: string) {
  const qc = useQueryClient();
  const key = messagesKey(projectId);
  return useQuery({
    queryKey: key,
    queryFn: async ({ signal }) => {
      const page = await api<Conversation>(path(side, projectId), { signal });
      const known = qc.getQueryData<Conversation>(key);
      const isNew = (m: ProjectMessage) => !known?.items.some((k) => k.id === m.id);
      if (known && page.items.some((m) => m.attachments.length > 0 && isNew(m))) {
        void qc.invalidateQueries({ queryKey: documentsKey(projectId) });
      }
      return withNewest(known, page);
    },
    staleTime: 0,
    refetchInterval: (query) => (query.state.error instanceof ApiError && query.state.error.status < 500 ? false : POLL_MS),
    refetchOnWindowFocus: true,
  });
}

export function useOlderMessages(side: Side, projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (before: string) => api<Conversation>(`${path(side, projectId)}?before=${before}`),
    onSuccess: (page, before) =>
      qc.setQueryData<Conversation>(messagesKey(projectId), (known) =>
        known?.items[0]?.id === before ? { ...known, items: [...page.items, ...known.items], has_older: page.has_older } : known,
      ),
  });
}

export interface Draft {
  /** Stays the same when the same message is sent again, so the server saves it only once. */
  id: string;
  text: string;
  files: File[];
}

/** Text and files in one request: the server saves all of it or nothing. */
export async function sendMessage(qc: QueryClient, side: Side, projectId: string, draft: Draft, onProgress: (percent: number) => void) {
  const form = new FormData();
  form.append('id', draft.id);
  form.append('body', draft.text);
  draft.files.forEach((file) => form.append('files', file));
  try {
    const sent = await postForm<ProjectMessage>(path(side, projectId), form, onProgress);
    qc.setQueryData<Conversation>(messagesKey(projectId), (known) =>
      known && !known.items.some((m) => m.id === sent.id) ? { ...known, items: [...known.items, sent] } : known,
    );
    if (sent.attachments.length > 0) void qc.invalidateQueries({ queryKey: documentsKey(projectId) });
  } finally {
    void qc.invalidateQueries({ queryKey: messagesKey(projectId) });
  }
}

/** A removed document shows as unavailable in every message already loaded. */
export function markRemoved(qc: QueryClient, projectId: string, documentId: string) {
  qc.setQueryData<Conversation>(messagesKey(projectId), (known) =>
    known && {
      ...known,
      items: known.items.map((m) => ({ ...m, attachments: m.attachments.map((a) => (a.document_id === documentId ? { ...a, removed: true } : a)) })),
    },
  );
}
