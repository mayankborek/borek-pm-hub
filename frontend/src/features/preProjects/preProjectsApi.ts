import { useEffect, useRef } from 'react';
import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, applyAuth, retryUnlessClientError } from '@/shared/api/client';
import { env } from '@/shared/config/env';
import { useAuth } from '@/features/auth/AuthContext';
import { usePreProjectsTab } from '@/features/auth/permissionsApi';

/** Pre-Projects (CR 1) and the Project Offer on them (CR 2). The server decides who sees and changes what. */
export interface Person {
  id: string;
  name: string;
  email: string;
}

/** `reading`, `failed` and `draft`: an uploaded offer that AI reads and that is checked before it is sent. Saved with the form = locked. The Project Manager sees it from `sent` on and accepts it, which creates the project. `incomplete`: saved before offers held the project name, code and team; it is completed once. */
export type OfferStatus = 'reading' | 'failed' | 'draft' | 'locked' | 'sent' | 'accepted' | 'incomplete';

export interface PreProjectBrief {
  id: string;
  code: string;
  client_name: string;
  contact_name: string | null;
  account_manager: Person | null;
  project_manager: Person | null;
  project_type: string | null;
  size_tier: string | null;
  status: string;
  decision_date: string | null;
  offer_status: OfferStatus | null;
  /** Nobody has added an offer yet. False without a status: the offer was not sent to this Project Manager yet. */
  offer_missing: boolean;
  /** It began with the upload of its offer. Until that is read, `client_name` is only the name of the file. */
  made_from_offer: boolean;
  project_id: string | null;
  updated_at: string;
}

/** What a list shows of an offer, so that no list has to ask for each offer. */
export interface OfferCard {
  /** Null: written with the form. */
  file_name: string | null;
  /** Who uploaded the file (or saved the form), and when. */
  created_by: Person | null;
  created_at: string;
  /** Null: not known yet, see `made_from_offer`. */
  client: string | null;
  project_name: string | null;
  /** The beginning of it. */
  summary: string | null;
  start_date: string | null;
  end_date: string | null;
  phases: number;
  milestones: number;
  sent_by: Person | null;
  sent_at: string | null;
}

export interface PreProjectListItem extends PreProjectBrief {
  /** Null without an offer, and for the Project Manager until it is sent to them. */
  offer: OfferCard | null;
}

export interface PreProject extends PreProjectBrief {
  client_organisation_id: string | null;
  contact_position: string | null;
  problem_statement: string | null;
  second_meeting_date: string | null;
  source_ref: string | null;
  version: number;
  /** The Manager assigns the PM; every other detail is locked. */
  can_assign: boolean;
}

export interface PreProjectOptions {
  project_types: string[];
  size_tiers: string[];
  statuses: string[];
  project_managers: Person[];
  account_managers: Person[];
  /** Who can be a team member in an offer. */
  team: Person[];
}

export interface PreProjectPatch {
  project_manager_id: string | null;
}

export interface OfferPhase {
  name: string;
  start_date: string;
  end_date: string;
}
export interface OfferMilestone {
  title: string;
  phase: string | null;
  due_date: string;
  deliverable: string | null;
}
export interface OfferPlan {
  phases: OfferPhase[];
  milestones: OfferMilestone[];
}
/** The offer of a project that exists already: name, code, client and team are the project's. */
export interface ProjectOfferInput extends OfferPlan {
  summary: string | null;
  scope: string | null;
}
/** The offer on a Pre-Project: the project is created from exactly this. */
export interface OfferInput extends ProjectOfferInput {
  project_name: string;
  project_code: string;
  team: string[];
}
/** What is read. Offers saved before the lock have no project name, code or team. */
export interface OfferForm extends Omit<OfferInput, 'project_name' | 'project_code'> {
  client: string;
  project_name: string | null;
  project_code: string | null;
}
/** The same of an offer that AI read, once it is sent. */
export type ReadOfferForm = OfferForm & OfferDraftContent;

/** What AI found in an uploaded offer; what the offer does not say is null. */
export interface OfferDraftContent {
  project_name: string | null;
  client: string | null;
  summary: string | null;
  description: string | null;
  start_date: string | null;
  end_date: string | null;
  /** `page` of the PDF; null: not known, or added by hand. */
  phases: { name: string; start_date: string | null; end_date: string | null; description: string | null; page: number | null }[];
  milestones: { title: string; phase: string | null; due_date: string | null; deliverable: string | null; page: number | null }[];
  client_contacts: { name: string; role: string | null }[];
}
/** How the reading of an uploaded offer went, or goes. `message` is in English. */
export interface OfferReading {
  page_count: number | null;
  /** Only a picture: nothing on them was read. */
  pages_without_text: number[];
  failure: string | null;
  message: string | null;
  /** The client as the file names it; an existing Pre-Project keeps its own. */
  client?: string | null;
}

/** `field`: e.g. `project_name` or `phases.0.end_date`. `message` is in English. */
export interface OfferIssue {
  field: string;
  issue: string;
  message: string;
}
/** `issues` keep a draft from being sent, `warnings` do not. */
export interface OfferSendCheck {
  ready: boolean;
  issues: OfferIssue[];
  warnings: OfferIssue[];
}
export interface OfferAssignment {
  client_organisation: { id: string; name: string } | null;
  account_manager: Person | null;
  /** Who the offer goes to, or was sent to. */
  project_manager: Person | null;
  /** Suggestions are shown, never applied. */
  suggested_project_manager: Person | null;
  suggested_account_manager: Person | null;
  can_assign_account_manager: boolean;
}
/** Only what changes; null clears. A list replaces the saved one: `saved_index` is the row it was, null: a new one. */
export interface OfferEdit extends Partial<Pick<OfferDraftContent, 'project_name' | 'client' | 'summary' | 'description' | 'start_date' | 'end_date' | 'client_contacts'>> {
  version: number;
  client_organisation_id?: string | null;
  account_manager_id?: string | null;
  phases?: (Omit<OfferDraftContent['phases'][number], 'page'> & { saved_index: number | null })[];
  milestones?: (Omit<OfferDraftContent['milestones'][number], 'page'> & { saved_index: number | null })[];
}

export interface OfferVersion {
  id: string;
  number: number;
  source: 'created' | 'uploaded';
  file_name: string | null;
  size_bytes: number | null;
  created_by: Person;
  created_at: string;
  edited_by: Person | null;
  sent_by: Person | null;
  sent_at: string | null;
  has_phases: boolean;
}

export interface Offer {
  id: string;
  pre_project_id: string | null;
  project_id: string | null;
  status: OfferStatus;
  current_version: number;
  version: number;
  versions: OfferVersion[];
  form: OfferForm | null;
  /** The content while the offer is read and checked. */
  draft: OfferDraftContent | null;
  reading: OfferReading | null;
  /** Of a `draft`. */
  send_check: OfferSendCheck | null;
  assignment: OfferAssignment | null;
  can_edit: boolean;
  team: Person[];
  can_send: boolean;
  can_accept: boolean;
  /** For the Project Manager of a sent offer: why the project can't be created from it now. */
  accept_issues?: OfferIssue[];
  updated_at: string;
}

export interface OfferState {
  offer: Offer | null;
  /** There is no offer yet, or it is incomplete. */
  can_add: boolean;
  missing: boolean;
  not_sent: boolean;
}

export interface CreatedProject {
  project_id: string;
  code: string;
  phases: number;
  milestones: number;
  team: number;
  /** Made from the client contacts. */
  stakeholders: number;
  warnings: OfferIssue[];
}

const KEY = ['pre-projects'] as const;

export const usePreProjects = (params: { q: string; status: string; offerStatus?: OfferStatus; withoutOffer?: boolean; page: number; pageSize?: number }, enabled = true) =>
  useQuery({
    queryKey: [...KEY, 'list', params],
    enabled,
    queryFn: () => {
      const query = new URLSearchParams({ page: String(params.page), page_size: String(params.pageSize ?? 25) });
      if (params.q.trim()) query.set('q', params.q.trim());
      if (params.status) query.set('status', params.status);
      if (params.offerStatus) query.set('offer_status', params.offerStatus);
      if (params.withoutOffer) query.set('without_offer', 'true');
      return api<{ items: PreProjectListItem[]; total: number; page: number; page_size: number; can_create: boolean }>(`/pre-projects?${query}`);
    },
    // A row that says "Reading" changes by itself; nothing is asked when there is none.
    refetchInterval: (q) => (q.state.data?.items.some((r) => r.offer_status === 'reading') ? 15_000 : false),
  });

/** How many offers wait for the signed-in Project Manager: the number in the sidebar. Not asked for the other roles.
 *  Under the key of the Pre-Projects, so accepting an offer (which refreshes them all) counts again at once. */
export function useWaitingOffers() {
  const qc = useQueryClient();
  const user = useAuth().user;
  const tab = usePreProjectsTab();
  const query = useQuery({
    queryKey: [...KEY, 'waiting', user?.id],
    enabled: user?.role === 'pm' && tab,
    queryFn: () => api<{ waiting: number }>('/pre-projects/waiting-offers'),
    select: (r) => r.waiting,
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
  });
  // The offers on screen follow the number instead of being asked for all the time as well.
  const count = query.data;
  const before = useRef(count);
  useEffect(() => {
    if (before.current !== undefined && count !== undefined && before.current !== count) void qc.invalidateQueries({ queryKey: [...KEY, 'list'] });
    before.current = count;
  }, [qc, count]);
  return query;
}

export const usePreProjectOptions = () =>
  useQuery({ queryKey: [...KEY, 'options'], queryFn: () => api<PreProjectOptions>('/pre-projects/options') });

export const usePreProject = (id: string | undefined) =>
  useQuery({ queryKey: [...KEY, 'one', id], enabled: !!id, queryFn: () => api<PreProject>(`/pre-projects/${id}`), retry: false });

export function useUpdatePreProject(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (d: PreProjectPatch & { version: number }) => api<PreProject>(`/pre-projects/${id}`, { method: 'PATCH', body: JSON.stringify(d) }),
    onSuccess: (record) => {
      qc.setQueryData([...KEY, 'one', id], record);
      void qc.invalidateQueries({ queryKey: [...KEY, 'list'] });
    },
    onError: () => void qc.invalidateQueries({ queryKey: [...KEY, 'one', id] }),
  });
}

/** Reading a file and saving, the same on a Pre-Project and on a project. */
function useOfferFile<T extends ProjectOfferInput>(path: string, onSaved: (state: OfferState) => void) {
  return {
    /** The phases and milestones found in a file; nothing is saved. */
    read: useMutation({
      mutationFn: (file: File) => {
        const body = new FormData();
        body.append('file', file);
        return api<OfferPlan>(`${path}/read-file`, { method: 'POST', body });
      },
    }),
    /** Save and lock, with the uploaded file when there is one. `version`: of an incomplete offer. */
    save: useMutation({
      mutationFn: ({ form, file, version }: { form: T; file: File | null; version?: number }) => {
        if (!file) return api<OfferState>(path, { method: 'PUT', body: JSON.stringify({ form, ...(version && { version }) }) });
        const body = new FormData();
        body.append('file', file);
        body.append('form', JSON.stringify(form));
        if (version) body.append('version', String(version));
        return api<OfferState>(`${path}/upload`, { method: 'POST', body });
      },
      onSuccess: onSaved,
    }),
  };
}

const offerKey = (id: string) => [...KEY, 'offer', id];

export function usePreProjectOffer(id: string | undefined) {
  const qc = useQueryClient();
  const key = id ?? '';
  const opened = useRef(''); // the offer this page has shown: asking again while AI reads is not another view
  return useQuery({
    queryKey: offerKey(key),
    enabled: !!id,
    queryFn: async () => {
      const poll = opened.current === key && qc.getQueryData<OfferState>(offerKey(key))?.offer?.status === 'reading';
      const state = await api<OfferState>(`/pre-projects/${key}/offer${poll ? '?poll=true' : ''}`);
      opened.current = key;
      return state;
    },
    retry: retryUnlessClientError,
    // Only while AI reads the offer: every 3 seconds, later every 10. Ends with the result, when the page is left,
    // and when the server refuses (no access any more).
    refetchInterval: (q) => {
      if (q.state.data?.offer?.status !== 'reading') return false;
      if (q.state.error instanceof ApiError && q.state.error.status < 500) return false;
      return q.state.dataUpdateCount <= 10 ? 3_000 : 10_000;
    },
  });
}

/** The record made from an uploaded offer, or the one the same file already has. With `recordId` the offer goes to that Pre-Project. */
function useOfferUpload<T>(file: (from: T) => File | Promise<File>, recordId?: string) {
  const qc = useQueryClient();
  return useMutation({
    networkMode: 'always', // without a connection it fails at once instead of waiting
    mutationFn: async (from: T) => {
      const body = new FormData();
      body.append('file', await file(from));
      return api<PreProject>(recordId ? `/pre-projects/${recordId}/offer/from-file` : '/pre-projects/from-offer', { method: 'POST', body });
    },
    // Somebody else was faster: the page shows the offer that is there now.
    onError: (err) => {
      if (!recordId || !(err instanceof ApiError) || err.status !== 409) return;
      void qc.invalidateQueries({ queryKey: offerKey(recordId) });
      void qc.invalidateQueries({ queryKey: [...KEY, 'one', recordId] });
    },
    onSuccess: (record) => {
      qc.setQueryData([...KEY, 'one', record.id], record);
      void qc.resetQueries({ queryKey: offerKey(record.id) }); // e.g. "could not read" from before
      void qc.invalidateQueries({ queryKey: [...KEY, 'list'] });
    },
  });
}

/** Upload an offer: AI starts reading. Its Pre-Project is created, unless it is there already (`recordId`). */
export const useUploadNewOffer = (recordId?: string) => useOfferUpload((file: File) => file, recordId);

/** After a failure the same file is read again on the same record, so nobody has to choose it again. */
export const useReadOfferAgain = (recordId?: string) =>
  useOfferUpload(async (offer: Offer) => {
    const version = offer.versions[0];
    return new File([await offerFile(offer, version)], version.file_name ?? 'offer.pdf', { type: 'application/pdf' });
  }, recordId);

/** Says when the offer on screen has been read, and refreshes what else shows its status. */
export function useOfferRead(id: string | undefined, status: OfferStatus | null | undefined, onRead: () => void) {
  const qc = useQueryClient();
  const before = useRef({ id, status });
  useEffect(() => {
    const finished = before.current.id === id && before.current.status === 'reading' && !!status && status !== 'reading';
    before.current = { id, status };
    if (!finished) return;
    void qc.invalidateQueries({ queryKey: [...KEY, 'one', id] }); // the client is known now
    void qc.invalidateQueries({ queryKey: [...KEY, 'list'] });
    if (status === 'draft') onRead();
  });
}

const acceptKey = (id: string) => [...KEY, 'accept', id];
/** The project is being created from this offer right now. */
export const useAccepting = (id: string) => useIsMutating({ mutationKey: acceptKey(id) }) > 0;

export function useOfferMutations(id: string) {
  const qc = useQueryClient();
  const done = (state: OfferState) => {
    qc.setQueryData(offerKey(id), state);
    void qc.invalidateQueries({ queryKey: [...KEY, 'one', id] });
    void qc.invalidateQueries({ queryKey: [...KEY, 'list'] });
  };
  const reload = () => {
    void qc.invalidateQueries({ queryKey: offerKey(id) });
    void qc.invalidateQueries({ queryKey: [...KEY, 'one', id] });
  };
  const post = <T,>(action: string, body: object) => api<T>(`/pre-projects/${id}/offer/${action}`, { method: 'POST', body: JSON.stringify(body) });
  const file = useOfferFile<OfferInput>(`/pre-projects/${id}/offer`, done);
  return {
    ...file,
    /** Edit the draft. The answer is the saved draft with its new version, issues and warnings. */
    edit: useMutation({
      networkMode: 'always', // without a connection it fails at once instead of waiting
      mutationFn: (d: OfferEdit) => api<OfferState>(`/pre-projects/${id}/offer`, { method: 'PATCH', body: JSON.stringify(d) }),
      onMutate: () => qc.cancelQueries({ queryKey: offerKey(id) }),
      onSuccess: done,
      onError: reload,
    }),
    send: useMutation({
      networkMode: 'always',
      mutationFn: (d: { version: number; project_manager_id?: string }) => post<OfferState>('send', d),
      onMutate: () => qc.cancelQueries({ queryKey: offerKey(id) }),
      onSuccess: done,
      onError: reload,
    }),
    accept: useMutation({
      mutationKey: acceptKey(id),
      networkMode: 'always',
      onMutate: () => qc.cancelQueries({ queryKey: offerKey(id) }),
      mutationFn: (version: number) => post<CreatedProject>('accept', { version }),
      onSuccess: () => {
        void qc.invalidateQueries({ queryKey: KEY });
        void qc.invalidateQueries({ queryKey: ['projects'] });
      },
      // It may just have been accepted in another window: the offers that wait are counted again too.
      onError: () => void qc.invalidateQueries({ queryKey: KEY }),
    }),
  };
}

// --- the offer of a delivery project (Manager workspace) -------------------------------------

export const useProjectOffer = (projectId: string) =>
  useQuery({ queryKey: ['project-offer', projectId], queryFn: () => api<OfferState>(`/projects/${projectId}/offer`), retry: false });

export function useProjectOfferMutations(projectId: string) {
  const qc = useQueryClient();
  return useOfferFile<ProjectOfferInput>(`/projects/${projectId}/offer`, (state) => qc.setQueryData(['project-offer', projectId], state));
}

/** Files need the auth header, so they are fetched. */
async function offerFile(offer: Offer, version: OfferVersion): Promise<Blob> {
  const headers = new Headers();
  applyAuth(headers);
  const path = version.source === 'uploaded' ? 'file' : 'pdf';
  const res = await fetch(`${env.apiBaseUrl}/offers/${offer.id}/versions/${version.number}/${path}`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  return res.blob();
}

/** The uploaded PDF as an address for a new tab (`#page=3` opens a page). To be revoked. */
export const offerPdfUrl = async (offer: Offer, version: OfferVersion) =>
  URL.createObjectURL(new Blob([await offerFile(offer, version)], { type: 'application/pdf' }));

/** ... and saved from a blob. */
export async function downloadOffer(offer: Offer, version: OfferVersion) {
  const url = URL.createObjectURL(await offerFile(offer, version));
  const a = document.createElement('a');
  a.href = url;
  a.download = version.file_name ?? `offer-v${version.number}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}

// --- create a Pre-Project (Manager) ------------------------------------------------------------

export interface PreProjectNew extends PreProjectPatch {
  client_name: string;
  contact_name: string | null;
  contact_position: string | null;
  account_manager_id: string | null;
  problem_statement: string | null;
  project_type: string | null;
  size_tier: string | null;
  decision_date: string | null;
  second_meeting_date: string | null;
  status?: string;
}

export function useCreatePreProject() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (d: PreProjectNew) => api<PreProject>('/pre-projects', { method: 'POST', body: JSON.stringify(d) }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: [...KEY, 'list'] }),
  });
}

// --- documents on a Pre-Project ------------------------------------------------------------------

export interface PreProjectDocument {
  id: string;
  file_name: string;
  content_type: string;
  size_bytes: number;
  uploaded_by: Person | null;
  created_at: string;
}
export interface DocumentList {
  items: PreProjectDocument[];
  can_upload: boolean;
}

const docsKey = (id: string) => [...KEY, 'documents', id];

export const usePreProjectDocuments = (id: string) =>
  useQuery({ queryKey: docsKey(id), queryFn: () => api<DocumentList>(`/pre-projects/${id}/documents`), retry: false });

export function useUploadPreProjectDocument(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => {
      const body = new FormData();
      body.append('file', file);
      return api<PreProjectDocument>(`/pre-projects/${id}/documents`, { method: 'POST', body });
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: docsKey(id) }),
  });
}

export async function downloadPreProjectDocument(recordId: string, doc: PreProjectDocument) {
  const headers = new Headers();
  applyAuth(headers);
  const res = await fetch(`${env.apiBaseUrl}/pre-projects/${recordId}/documents/${doc.id}/file`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = doc.file_name;
  a.click();
  URL.revokeObjectURL(url);
}
