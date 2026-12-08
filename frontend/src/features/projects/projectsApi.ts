import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, api } from '@/shared/api/client';
import { translate } from '@/shared/prefs/translate';
import type { Page, Project, ProjectInput } from './types';

export const qs = (params: Record<string, string | number | undefined>) => {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '') sp.set(k, String(v));
  const s = sp.toString();
  return s ? `?${s}` : '';
};

export const projectKeys = {
  all: ['projects'] as const,
  list: (q: string) => ['projects', 'list', q] as const,
  detail: (id: string) => ['projects', 'detail', id] as const,
};

/** GET /projects, scoped by the backend to what the user may see. 200 is the server's hard page-size cap. */
export const useProjects = (q = '') =>
  useQuery({
    queryKey: projectKeys.list(q),
    queryFn: () => api<Page<Project>>(`/projects${qs({ q: q.trim(), page_size: 200 })}`),
    placeholderData: keepPreviousData,
  });

export const useProject = (id: string) =>
  useQuery({
    queryKey: projectKeys.detail(id),
    queryFn: () => api<Project>(`/projects/${id}`),
    enabled: !!id,
  });

export const useCreateProject = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: ProjectInput & { members?: { user_id: string }[] }) => api<Project>('/projects', { method: 'POST', body: JSON.stringify(input) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: projectKeys.all }),
  });
};

/** `code` is immutable after creation, so it is not sent. */
export const useUpdateProject = (id: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ input, version }: { input: Omit<ProjectInput, 'code'>; version: number }) =>
      api<Project>(`/projects/${id}`, { method: 'PATCH', body: JSON.stringify({ ...input, version }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: projectKeys.all }),
  });
};

/** Applies the difference between the saved member list and the edited one (POST / DELETE /projects/{id}/members). */
export const useSyncMembers = (id: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ add, remove }: { add: string[]; remove: string[] }) => {
      for (const user_id of add) await api(`/projects/${id}/members`, { method: 'POST', body: JSON.stringify({ user_id }) });
      for (const user_id of remove) await api(`/projects/${id}/members/${user_id}`, { method: 'DELETE' });
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ['projects', 'members', id] }),
  });
};

/** POST /projects/{id}/members: adds one existing person to the project. */
export const useAddMember = (id: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (user_id: string) => api(`/projects/${id}/members`, { method: 'POST', body: JSON.stringify({ user_id }) }),
    onSettled: () => qc.invalidateQueries({ queryKey: ['projects', 'members', id] }),
  });
};

/** DELETE /projects/{id}/members/{user_id}: their tasks in this project become unassigned. */
export const useRemoveMember = (id: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (user_id: string) => api(`/projects/${id}/members/${user_id}`, { method: 'DELETE' }),
    onSettled: () => qc.invalidateQueries({ queryKey: ['projects', 'members', id] }),
  });
};

/** GET /projects/categories: category names already in use (plus any picklist values), most used first. Suggestions only. */
export const useProjectCategories = () =>
  useQuery({
    queryKey: ['projects', 'categories'],
    queryFn: () => api<{ name: string; project_count: number }[]>('/projects/categories'),
    staleTime: 60_000,
    select: (items) => items.map((c) => c.name),
  });

/** GET /picklists: the PM-editable dropdown values. Returns the active values of one list, or [] while loading. */
export const usePicklist = (key: string) =>
  useQuery({
    queryKey: ['picklists'],
    queryFn: () => api<{ key: string; values: { value: string; is_active: boolean }[] }[]>('/picklists'),
    staleTime: 60_000,
    select: (lists) => lists.find((l) => l.key === key)?.values.filter((v) => v.is_active).map((v) => v.value) ?? [],
  });

export interface FieldErrors {
  [field: string]: string;
}

/** Maps the backend error shape ({ error: { message, details: [{ field, issue }] } }) to form errors. */
export function parseApiError(err: unknown): { message: string; fields: FieldErrors } {
  if (err instanceof ApiError) {
    const e = (err.body as { error?: { message?: string; details?: { field?: string; issue?: string }[] } } | undefined)?.error;
    const fields: FieldErrors = {};
    for (const d of e?.details ?? []) if (d.field) fields[d.field] = d.issue ?? translate('Invalid value');
    if (err.status === 403) return { message: translate('You do not have permission to do this.'), fields };
    if (err.status === 409) return { message: e?.message ?? translate('This project was changed by someone else. Reload and try again.'), fields };
    return { message: e?.message ?? translate('Request failed ({n}).', { n: err.status }), fields };
  }
  return { message: translate('Could not reach the server. Check your connection and try again.'), fields: {} };
}
