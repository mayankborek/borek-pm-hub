import { api, ApiError, setApiToken } from '@/shared/api/client';
import type { Role, User } from './types';

export class NoAccessError extends Error {}
export class InvalidCredentialsError extends Error {}

/** The API's error code ({ error: { code } }), when the failure came from the server. */
export function errorCode(e: unknown): string | undefined {
  return e instanceof ApiError ? (e.body as { error?: { code?: string } } | undefined)?.error?.code : undefined;
}

interface UserOut {
  id: string;
  name: string;
  email: string;
  role: string;
  sign_in_method?: 'microsoft' | 'password';
}

const ROLES: readonly Role[] = ['pm', 'developer', 'client', 'admin', 'account_manager', 'manager'];

/** Rejects an unknown role instead of casting it, so the UI never runs with a role it does not understand. */
function toUser(u: UserOut): User {
  if (!ROLES.includes(u.role as Role)) throw new NoAccessError();
  return { id: u.id, name: u.name, email: u.email, role: u.role as Role, signInMethod: u.sign_in_method ?? 'password' };
}

interface LoginOut {
  access_token: string;
  user: UserOut;
}

/**
 * POST /auth/login checks the password and returns a bearer token (staff outside Microsoft, and clients).
 * With `rememberMe` the token lasts 7 days and is kept on this device; otherwise 8 hours and until the browser closes.
 * There is no fallback: if the sign-in fails it does not skip the check.
 */
export async function signInWithPassword(email: string, password: string, rememberMe = false): Promise<User> {
  try {
    const res = await api<LoginOut>('/auth/login', { method: 'POST', body: JSON.stringify({ email: email.trim(), password, remember_me: rememberMe }) });
    setApiToken(res.access_token, rememberMe);
    return toUser(res.user);
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) throw new InvalidCredentialsError();
    throw e;
  }
}

/** GET /auth/me: the server's view of the signed-in user (role included). Rejects with ApiError(401) if the session is invalid. */
export async function fetchMe(): Promise<User> {
  return toUser(await api<UserOut>('/auth/me'));
}

/**
 * POST /auth/logout ends all of this user's sessions on the server. Best effort: the local session
 * is cleared by the caller whether or not this succeeds (offline, already expired, or an API without the route).
 */
export async function logoutOnServer(): Promise<void> {
  try {
    await api<void>('/auth/logout', { method: 'POST' });
  } catch {
    /* the caller signs out locally regardless */
  }
}
