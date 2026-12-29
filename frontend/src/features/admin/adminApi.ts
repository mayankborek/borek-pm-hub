import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/shared/api/client';
import { qs } from '@/features/projects/projectsApi';

export type AssignableRole = 'admin' | 'manager' | 'account_manager' | 'pm' | 'developer';
export type StatusFilter = 'all' | 'active' | 'inactive';

export interface AdminUser {
  id: string;
  name: string;
  email: string;
  role: string;
  is_active: boolean;
  join_date: string | null;
  job_title: string | null;
  organisation: { id: string; name: string } | null;
  password_set: boolean;
  invite_pending: boolean;
  /** Signs in with Microsoft: no password and no sign-in links. */
  microsoft_sign_in?: boolean;
  projects: { id: string; code: string; name: string }[];
}

interface AdminUserList {
  items: AdminUser[];
  total: number;
  active_total: number;
  page: number;
  page_size: number;
}

/**
 * A new sign-in link. `url` is there only when the server could not email it (hand it over yourself; shown once);
 * when it was emailed (`emailed` true) only the person gets it, so `url` is null (security review S2, 14.12.2026).
 */
export interface InviteLink {
  url: string | null;
  expires_at: string;
  emailed?: boolean;
}

/** `invite` is null for staff while Microsoft sign-in is on: they sign in with Microsoft, no link is made. */
export interface CreatedUser {
  user: AdminUser;
  invite: InviteLink | null;
}

export interface UserInput {
  name: string;
  email: string;
  role: AssignableRole;
  join_date?: string | null;
  job_title?: string | null;
}

export const ROLE_LABEL: Record<string, string> = {
  admin: 'Administrator',
  pm: 'Project Manager',
  developer: 'Developer',
  manager: 'Manager',
  account_manager: 'Account Manager',
  client: 'Client',
};

export const ASSIGNABLE_ROLES: AssignableRole[] = ['admin', 'manager', 'account_manager', 'pm', 'developer'];

const keys = {
  all: ['admin', 'users'] as const,
  list: (q: string, role: string, status: string) => ['admin', 'users', 'list', q, role, status] as const,
};

/** GET /admin/users (administrator only). The API sends at most 100 per page, so this reads every page. */
export const useAdminUsers = (q: string, role: string, status: StatusFilter) =>
  useQuery({
    queryKey: keys.list(q, role, status),
    queryFn: async () => {
      const items: AdminUser[] = [];
      for (let page = 1; ; page++) {
        const result = await api<AdminUserList>(`/admin/users${qs({ q: q.trim(), role, status: status === 'all' ? '' : status, page, page_size: 100 })}`);
        items.push(...result.items);
        if (!result.items.length || items.length >= result.total) return { ...result, items };
      }
    },
    placeholderData: keepPreviousData,
  });

function useUserMutation<V, R>(fn: (v: V) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: keys.all }) });
}

export const useCreateUser = () =>
  useUserMutation((input: UserInput) => api<CreatedUser>('/admin/users', { method: 'POST', body: JSON.stringify(input) }));

export const useUpdateUser = () =>
  useUserMutation(({ id, ...body }: Partial<UserInput> & { id: string }) =>
    api<AdminUser>(`/admin/users/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  );

export const useSetUserActive = () =>
  useUserMutation(({ id, active }: { id: string; active: boolean }) =>
    api<AdminUser>(`/admin/users/${id}/${active ? 'activate' : 'deactivate'}`, { method: 'POST' }),
  );

export const useNewInvite = () => useUserMutation((id: string) => api<CreatedUser>(`/admin/users/${id}/invite`, { method: 'POST' }));
