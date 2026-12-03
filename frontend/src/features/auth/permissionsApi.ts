import { useQuery } from '@tanstack/react-query';
import { api } from '@/shared/api/client';
import { useAuth } from './AuthContext';

/** GET /me/permissions: the signed-in user's role matrix row as on/off flags (e.g. `create_projects`). */
export const useMyPermissions = () => {
  const userId = useAuth().user?.id;
  return useQuery({
    queryKey: ['me', 'permissions', userId],
    enabled: !!userId,
    staleTime: 60_000,
    queryFn: () => api<{ role: string; permissions: Record<string, boolean> }>('/me/permissions'),
    select: (r) => r.permissions,
  });
};
