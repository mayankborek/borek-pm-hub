import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, applyAuth } from '@/shared/api/client';
import { env } from '@/shared/config/env';

/** Pre-Projects (CR 1) and the Project Offer on them (CR 2). The server decides who sees and changes what. */
export interface Person {
  id: string;
  name: string;
  email: string;
}

/** Saved = locked. The Project Manager sees it from `sent` on and accepts it, which creates the project. `incomplete`: saved before offers held the project name, code and team; it is completed once. */
export type OfferStatus = 'locked' | 'sent' | 'accepted' | 'incomplete';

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
  project_id: string | null;
  updated_at: string;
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

export interface OfferVersion {
  id: string;
  number: number;
  source: 'created' | 'uploaded';
  file_name: string | null;
  size_bytes: number | null;
  created_by: Person;
  created_at: string;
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
  team: Person[];
  can_send: boolean;
  can_accept: boolean;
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
}

const KEY = ['pre-projects'] as const;

export const usePreProjects = (params: { q: string; status: string; page: number; pageSize?: number }, enabled = true) =>
  useQuery({
    queryKey: [...KEY, 'list', params],
    enabled,
    queryFn: () => {
      const query = new URLSearchParams({ page: String(params.page), page_size: String(params.pageSize ?? 25) });
      if (params.q.trim()) query.set('q', params.q.trim());
      if (params.status) query.set('status', params.status);
      return api<{ items: PreProjectBrief[]; total: number; page: number; page_size: number; can_create: boolean }>(`/pre-projects?${query}`);
    },
  });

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

export const usePreProjectOffer = (id: string | undefined) =>
  useQuery({ queryKey: offerKey(id ?? ''), enabled: !!id, queryFn: () => api<OfferState>(`/pre-projects/${id}/offer`) });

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
    send: useMutation({ mutationFn: (version: number) => post<OfferState>('send', { version }), onSuccess: done, onError: reload }),
    accept: useMutation({
      mutationFn: (version: number) => post<CreatedProject>('accept', { version }),
      onSuccess: () => {
        void qc.invalidateQueries({ queryKey: KEY });
        void qc.invalidateQueries({ queryKey: ['projects'] });
      },
      onError: reload,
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

/** Files need the auth header, so they are fetched and saved from a blob. */
export async function downloadOffer(offer: Offer, version: OfferVersion) {
  const headers = new Headers();
  applyAuth(headers);
  const path = version.source === 'uploaded' ? 'file' : 'pdf';
  const res = await fetch(`${env.apiBaseUrl}/offers/${offer.id}/versions/${version.number}/${path}`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  const url = URL.createObjectURL(await res.blob());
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
