import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, applyAuth } from '@/shared/api/client';
import { env } from '@/shared/config/env';

/** Pre-Projects (CR 1) and the Project Offer on them (CR 2). The server decides who sees and changes what. */
export interface Person {
  id: string;
  name: string;
  email: string;
}

export type OfferStatus = 'draft' | 'sent' | 'accepted' | 'declined';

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
  can_edit: boolean;
  can_assign: boolean;
  can_create_project: boolean;
}

export interface PreProjectOptions {
  project_types: string[];
  size_tiers: string[];
  statuses: string[];
  project_managers: Person[];
  account_managers: Person[];
}

export type PreProjectPatch = Partial<{
  client_name: string;
  contact_name: string | null;
  contact_position: string | null;
  account_manager_id: string | null;
  project_manager_id: string | null;
  problem_statement: string | null;
  project_type: string | null;
  size_tier: string | null;
  status: string;
  decision_date: string | null;
  second_meeting_date: string | null;
}>;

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
export interface OfferForm {
  client: string;
  summary: string | null;
  scope: string | null;
  phases: OfferPhase[];
  milestones: OfferMilestone[];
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
  extraction: OfferForm | null;
  can_edit: boolean;
  can_create_project: boolean;
  updated_at: string;
}

export interface OfferState {
  offer: Offer | null;
  can_edit: boolean;
}

export interface ProjectFromOffer {
  offer_version: number;
  code: string;
  name: string;
  description: string | null;
  start_date: string | null;
  target_end_date: string | null;
  client_organisation_id: string | null;
  phases: OfferPhase[];
  milestones: OfferMilestone[];
}

const KEY = ['pre-projects'] as const;

export const usePreProjects = (params: { q: string; status: string; page: number }, enabled = true) =>
  useQuery({
    queryKey: [...KEY, 'list', params],
    enabled,
    queryFn: () => {
      const query = new URLSearchParams({ page: String(params.page), page_size: '25' });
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
  return {
    save: useMutation({
      mutationFn: (d: { form: OfferForm; version: number | null }) => api<OfferState>(`/pre-projects/${id}/offer`, { method: 'PUT', body: JSON.stringify(d) }),
      onSuccess: done,
    }),
    upload: useMutation({
      mutationFn: ({ file, version }: { file: File; version: number | null }) => {
        const body = new FormData();
        body.append('file', file);
        if (version) body.append('version', String(version));
        return api<OfferState>(`/pre-projects/${id}/offer/upload`, { method: 'POST', body });
      },
      onSuccess: done,
    }),
    status: useMutation({
      mutationFn: (d: { version: number; status: OfferStatus }) => api<OfferState>(`/pre-projects/${id}/offer/status`, { method: 'POST', body: JSON.stringify(d) }),
      onSuccess: done,
      onError: () => void qc.invalidateQueries({ queryKey: offerKey(id) }),
    }),
  };
}

export const useProjectPreview = (id: string, enabled: boolean) =>
  useQuery({ queryKey: [...KEY, 'preview', id], enabled, retry: false, gcTime: 0, queryFn: () => api<ProjectFromOffer>(`/pre-projects/${id}/create-project`) });

export function useCreateProjectFromOffer(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (d: ProjectFromOffer) => api<{ project_id: string; code: string; phases: number; milestones: number }>(`/pre-projects/${id}/create-project`, { method: 'POST', body: JSON.stringify(d) }),
    onSuccess: () => {
      qc.removeQueries({ queryKey: [...KEY, 'preview', id] }); // the project exists now: nothing left to preview
      void qc.invalidateQueries({ queryKey: KEY });
    },
  });
}

// --- the offer of a delivery project (Manager workspace) -------------------------------------

export const useProjectOffer = (projectId: string) =>
  useQuery({ queryKey: ['project-offer', projectId], queryFn: () => api<OfferState>(`/projects/${projectId}/offer`), retry: false });

export function useUploadProjectOffer(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, version }: { file: File; version: number | null }) => {
      const body = new FormData();
      body.append('file', file);
      if (version) body.append('version', String(version));
      return api<OfferState>(`/projects/${projectId}/offer/upload`, { method: 'POST', body });
    },
    onSuccess: (state) => qc.setQueryData(['project-offer', projectId], state),
  });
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

export const emptyForm = (client: string): OfferForm => ({ client, summary: null, scope: null, phases: [], milestones: [] });

// --- create a Pre-Project (Manager) ------------------------------------------------------------

export type PreProjectNew = PreProjectPatch & { client_name: string };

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
