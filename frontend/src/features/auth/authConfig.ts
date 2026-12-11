import { useQuery } from '@tanstack/react-query';
import { publicApi } from '@/shared/api/client';

export interface MicrosoftConfig {
  tenant_id: string;
  client_id: string;
  authority: string;
  scopes: string[];
}

/** GET /auth/config (public): which sign-in options to show, plus what MSAL needs. */
export interface AuthConfig {
  dev_user_picker: boolean;
  password_sign_in: boolean;
  /** Absent until the backend with email support is deployed: treated as false. */
  password_reset?: boolean;
  microsoft_sign_in: boolean;
  microsoft: MicrosoftConfig | null;
}

let pending: Promise<AuthConfig> | null = null;

/**
 * One request per page load; a failure is not remembered, so the next caller tries again. Public, so it uses
 * `publicApi`: the Microsoft token refresh needs this config, and must not wait for itself (FE-51).
 */
export function loadAuthConfig(): Promise<AuthConfig> {
  pending ??= publicApi<AuthConfig>('/auth/config').catch((e) => {
    pending = null;
    throw e;
  });
  return pending;
}

export const useAuthConfig = () =>
  useQuery({ queryKey: ['auth-config'], queryFn: loadAuthConfig, staleTime: Infinity, retry: 1 });

/** Can the person ask for a password reset link? Only when the server says so. */
export const usePasswordReset = () => useAuthConfig().data?.password_reset === true;
