import { env } from '@/shared/config/env';
import { translate as t } from '@/shared/prefs/translate';

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public body?: unknown,
    /** Seconds from the Retry-After header (429), when the server sent one. */
    public retryAfter?: number,
  ) {
    super(message);
  }
}

/** Retry-After is either delay-seconds or an HTTP date; returns whole seconds, or undefined if absent/unparseable. */
function parseRetryAfter(value: string | null): number | undefined {
  if (!value) return undefined;
  const secs = Number(value);
  if (Number.isFinite(secs)) return Math.max(0, Math.ceil(secs));
  const at = Date.parse(value);
  return Number.isNaN(at) ? undefined : Math.max(0, Math.ceil((at - Date.now()) / 1000));
}

/**
 * The API's message plus its request_id ({ error: { message }, request_id }), so a failure can be traced in the backend logs.
 * Input the person can correct themselves (422 with details, file type or size) shows the server's reason instead, without the id.
 */
export function describeApiError(err: unknown, fallback: string): string {
  if (!(err instanceof ApiError)) return fallback;
  const body = err.body as { error?: { code?: string; message?: string; details?: { message?: string }[] }; request_id?: string } | undefined;
  const reasons = err.status === 422 ? (body?.error?.details ?? []).map((d) => d.message).filter((m): m is string => !!m) : [];
  if (reasons.length) return [...new Set(reasons)].map((m) => t(m)).join(' ');
  if (err.status === 415 && body?.error?.message) return t(body.error.message);
  let message = body?.error?.message ?? `${fallback} (${err.status})`;
  if (err.status === 429 || body?.error?.code === 'RATE_LIMITED') {
    message = err.retryAfter !== undefined ? t('Too many requests. Try again in {n} s.', { n: err.retryAfter }) : t('Too many requests. Try again shortly.');
  } else if (err.status === 413 || body?.error?.code === 'PAYLOAD_TOO_LARGE') {
    return t('That request is too large.');
  }
  return body?.request_id ? `${message} (${t('request')} ${body.request_id})` : message;
}

// Phase 1 auth: the selected seeded user id is sent on every request
// (X-Dev-User-Id). Replaced by a bearer token when Entra ID is added.
// Browser storage holds only these credentials, never profile data or the role: both are editable
// by the user, so they are a way to resume a session, not proof of who someone is or what they may do.
// The server's answer (GET /auth/me) is the only source of identity in the UI.
const DEV_USER_KEY = 'borek.dev-user';
let devUserId: string | null = null;
try {
  devUserId = sessionStorage.getItem(DEV_USER_KEY);
} catch {
  /* storage unavailable: the session just won't survive a reload */
}
export const getApiUser = () => devUserId;
export const setApiUser = (id: string | null) => {
  devUserId = id;
  try {
    if (id) sessionStorage.setItem(DEV_USER_KEY, id);
    else sessionStorage.removeItem(DEV_USER_KEY);
  } catch {
    /* ignore */
  }
};

// AUTH_MODE=local: the bearer token from POST /auth/login. Kept for the browser session (sessionStorage), or
// on this device (localStorage) when the person ticked "Keep me signed in on this device".
const TOKEN_KEY = 'borek.token';
let apiToken: string | null = null;
/** True when the sign-in lives in localStorage, so it outlasts the tab and the browser. */
let remembered = false;
try {
  apiToken = localStorage.getItem(TOKEN_KEY);
  remembered = apiToken !== null;
  apiToken ??= sessionStorage.getItem(TOKEN_KEY);
} catch {
  /* storage unavailable: the session just won't survive a reload */
}
const keepStore = () => (remembered ? localStorage : sessionStorage);
/** Writes `key` where the current sign-in lives and removes it from the other store. */
function putKept(key: string, value: string) {
  try {
    (remembered ? sessionStorage : localStorage).removeItem(key);
    keepStore().setItem(key, value);
  } catch {
    /* ignore */
  }
}
function dropKept(key: string) {
  try {
    sessionStorage.removeItem(key);
    localStorage.removeItem(key);
  } catch {
    /* ignore */
  }
}
export const hasApiToken = () => apiToken !== null;
/** True when a stored credential exists that still has to be checked with the server. */
export const hasStoredCredentials = () => apiToken !== null || devUserId !== null;
/** `remember` chooses where a new sign-in is kept; leave it out to keep the current choice (a token refresh). */
export const setApiToken = (token: string | null, remember: boolean = remembered) => {
  apiToken = token;
  if (!token) {
    setTokenRefresher(null);
    remembered = false;
    dropKept(TOKEN_KEY);
    return;
  }
  const moved = remember !== remembered;
  remembered = remember;
  putKept(TOKEN_KEY, token);
  // A refresher already running keeps its flag with the token.
  if (moved && refresher) putKept(SSO_KEY, '1');
};

// Microsoft access tokens last about an hour. While a Microsoft session is active, `refresher` returns a
// current token (MSAL answers from its cache until shortly before expiry); it is asked before each API call
// and every few minutes, so the synchronous `applyAuth` used by downloads always finds a valid one.
const SSO_KEY = 'borek.sso';
let refresher: (() => Promise<string | null>) | null = null;
let refreshing: Promise<void> | null = null;
let refreshTimer: ReturnType<typeof setInterval> | undefined;

/** A silent refresh that never answers (throttled background tab, dropped network, blocked iframe) must not hold every API call. */
const REFRESH_TIMEOUT_MS = 15_000;
const TIMED_OUT = Symbol('timed out');

/** Whether a JWT's `exp` has passed. Only used to decide when to stop waiting, never to trust the token (the server checks it). */
function isExpired(token: string | null): boolean {
  if (!token) return true;
  try {
    const payload = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))) as { exp?: unknown };
    return typeof payload.exp === 'number' && payload.exp * 1000 <= Date.now();
  } catch {
    return false; // not a JWT we can read: let the server decide
  }
}

/** The person has to sign in again: drop the session and hand over to the sign-in page (no request with a dead token). */
function endSession() {
  setApiToken(null);
  onUnauthorized?.();
}

/**
 * FE-51: `refreshing` is set BEFORE the refresher runs, so every call made meanwhile waits for this one
 * refresh instead of starting another. (It used to be set after the refresher returned; the refresher's own
 * GET /auth/config went through `api()`, which started a new refresh, and so on: hundreds of requests until
 * Chrome ran out of connections and the app stayed on "Loading…".) The refresher must never call `api()`.
 */
function refreshToken(): Promise<void> {
  const ask = refresher;
  if (!ask) return Promise.resolve();
  if (refreshing) return refreshing;
  refreshing = Promise.resolve()
    .then(() =>
      Promise.race([ask(), new Promise<typeof TIMED_OUT>((resolve) => setTimeout(() => resolve(TIMED_OUT), REFRESH_TIMEOUT_MS))]),
    )
    .then(
      (token) => {
        if (token === TIMED_OUT) {
          if (isExpired(apiToken)) endSession();
        } else if (token) {
          apiToken = token;
          putKept(TOKEN_KEY, token);
        } else {
          endSession(); // Microsoft needs the person to sign in again
        }
      },
      () => {
        // Renewal failed (no network, blocked iframe): keep a token that is still valid, end an expired one.
        if (isExpired(apiToken)) endSession();
      },
    )
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

export function setTokenRefresher(fn: (() => Promise<string | null>) | null) {
  refresher = fn;
  clearInterval(refreshTimer);
  if (fn) putKept(SSO_KEY, '1');
  else dropKept(SSO_KEY);
  if (fn) refreshTimer = setInterval(() => void refreshToken(), 4 * 60 * 1000);
}

/** True when this browser session was started with Microsoft (a reload resumes it). */
export function hasMicrosoftSession(): boolean {
  try {
    return apiToken !== null && (sessionStorage.getItem(SSO_KEY) !== null || localStorage.getItem(SSO_KEY) !== null);
  } catch {
    return false;
  }
}

/** Auth headers for the current session: bearer token when signed in with a password, else the dev user id. */
export function applyAuth(headers: Headers) {
  if (apiToken) headers.set('Authorization', `Bearer ${apiToken}`);
  else if (devUserId) headers.set('X-Dev-User-Id', devUserId);
}

// Set by AuthProvider. `endSession` above reads it when it runs, long after this module has loaded.
let onUnauthorized: (() => void) | null = null;
/** AuthProvider registers this so any 401 ends the session in one place. */
export const setUnauthorizedHandler = (fn: (() => void) | null) => {
  onUnauthorized = fn;
};

/**
 * Public routes (GET /auth/config): no credentials and no token refresh. The refresh itself needs the
 * config, so going through `api()` here is what caused the FE-51 loop.
 */
export async function publicApi<T>(path: string): Promise<T> {
  const res = await fetch(`${env.apiBaseUrl}${path}`, { headers: { Accept: 'application/json' } });
  if (!res.ok) {
    const body = await res.json().catch(() => undefined);
    throw new ApiError(res.status, res.statusText, body, parseRetryAfter(res.headers.get('Retry-After')));
  }
  return (await res.json()) as T;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set('Accept', 'application/json');
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json');
  await refreshToken();
  applyAuth(headers);

  const res = await fetch(`${env.apiBaseUrl}${path}`, { ...init, headers });
  if (!res.ok) {
    if (res.status === 401 && (apiToken || devUserId)) onUnauthorized?.();
    const body = await res.json().catch(() => undefined);
    throw new ApiError(res.status, res.statusText, body, parseRetryAfter(res.headers.get('Retry-After')));
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}
