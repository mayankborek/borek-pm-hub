import type { ReactElement } from 'react';
import { Navigate, Outlet, useLocation, useOutletContext } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import type { Role } from '@/features/auth/types';
import { useMyPermissions } from '@/features/auth/permissionsApi';
import { homeFor, landingFor, paths } from './routes';

/** Anonymous users go to /login and come back to where they were headed. */
export function RequireAuth() {
  const { user } = useAuth();
  const location = useLocation();
  if (!user) {
    return <Navigate to={paths.login} replace state={{ from: location.pathname + location.search }} />;
  }
  return <Outlet />;
}

/** The staff app is not for clients, admins or account managers: they have their own shells. */
export function StaffOnly() {
  const { user } = useAuth();
  if (user?.role === 'client') return <Navigate to={paths.clientHome} replace />;
  if (user?.role === 'admin') return <Navigate to={paths.adminUsers} replace />;
  if (user?.role === 'account_manager') return <Navigate to={paths.amHome} replace />;
  return <Outlet />;
}

/** Signed-in users should not see the login page. Also runs right after signing in, so it knows the page they asked for. */
export function RedirectIfAuthed() {
  const { user } = useAuth();
  const from = (useLocation().state as { from?: string } | null)?.from;
  if (user) return <Navigate to={landingFor(user.role, from)} replace />;
  return <Outlet />;
}

/** UX gate only. The backend is the real enforcement of permissions. */
export function RequireRole({ roles }: { roles: Role[] }) {
  const { user } = useAuth();
  // Pass the parent layout's context through
  const context = useOutletContext();
  if (!user) return null;
  if (!roles.includes(user.role)) return <Navigate to={paths.forbidden} replace />;
  return <Outlet context={context} />;
}

/** Waits for GET /me/permissions, then lets the user in only when the role matrix switch `key` is on. UX gate only. */
export function RequirePermission({ permission }: { permission: string }) {
  const { data, isPending } = useMyPermissions();
  if (isPending) return null;
  if (!data?.[permission]) return <Navigate to={paths.forbidden} replace />;
  return <Outlet />;
}

/** "/" sends each role to its landing page. */
export function RoleHome() {
  const { user } = useAuth();
  return <Navigate to={user ? homeFor(user.role) : paths.login} replace />;
}

/** Developers get their own screens (borek-flow-screens) at the shared staff URLs; everyone else keeps the PM ones. */
export function ByRole({ developer, other }: { developer: ReactElement; other: ReactElement }) {
  const { user } = useAuth();
  return user?.role === 'developer' ? developer : other;
}
