import type { PublicClientApplication } from '@azure/msal-browser';
import { hasMicrosoftSession, setApiToken, setTokenRefresher } from '@/shared/api/client';
import { loadAuthConfig } from './authConfig';
import { fetchMe } from './authService';

/** Set when a redirect sign-in fails after Microsoft accepted the person (e.g. a client account), so the login page can say why. */
const FLASH_KEY = 'borek.signin-error';

/** "Keep me signed in" is chosen before the redirect to Microsoft and the page reloads on the way back, so the choice waits in localStorage. */
const REMEMBER_KEY = 'borek.remember-ms';

function wantsRemember(): boolean {
  try {
    return localStorage.getItem(REMEMBER_KEY) === '1';
  } catch {
    return false;
  }
}

let appPromise: Promise<{ app: PublicClientApplication; scopes: string[] }> | null = null;
/** Where the running MSAL instance keeps its account; a different choice needs a new instance. */
let appRemembers = false;

function getApp() {
  appPromise ??= (async () => {
    const cfg = (await loadAuthConfig()).microsoft;
    if (!cfg) throw new Error('Microsoft sign-in is not configured');
    // Loaded only here, so people who never use Microsoft sign-in never download MSAL.
    const { PublicClientApplication } = await import('@azure/msal-browser');
    appRemembers = wantsRemember();
    const app = new PublicClientApplication({
      auth: { clientId: cfg.client_id, authority: cfg.authority, redirectUri: window.location.origin },
      // Remembered: a new tab or a reopened browser finds the Microsoft account without another click.
      cache: { cacheLocation: appRemembers ? 'localStorage' : 'sessionStorage' },
    });
    await app.initialize();
    return { app, scopes: cfg.scopes };
  })().catch((e) => {
    appPromise = null;
    throw e;
  });
  return appPromise;
}

/** A current access token for the API (MSAL returns its cache until shortly before expiry). Null when the person must sign in again. */
export async function acquireMicrosoftToken(): Promise<string | null> {
  const { app, scopes } = await getApp();
  const account = app.getActiveAccount() ?? app.getAllAccounts()[0];
  if (!account) return null;
  try {
    return (await app.acquireTokenSilent({ scopes, account, redirectUri: `${window.location.origin}/redirect.html` })).accessToken;
  } catch (e) {
    if ((e as Error).name === 'InteractionRequiredAuthError') return null;
    throw e;
  }
}

/** Sends the browser to Microsoft; the result is picked up by `completeMicrosoftRedirect` when it comes back. */
export async function startMicrosoftSignIn(remember = false): Promise<void> {
  try {
    if (remember) localStorage.setItem(REMEMBER_KEY, '1');
    else localStorage.removeItem(REMEMBER_KEY);
  } catch {
    /* the sign-in then simply lasts for this browser session */
  }
  if (appPromise && appRemembers !== remember) appPromise = null;
  const { app, scopes } = await getApp();
  await app.loginRedirect({ scopes, prompt: 'select_account' });
}

/** Keep the bearer token fresh for the rest of this browser session (also after a reload). */
export function activateMicrosoftSession() {
  setTokenRefresher(acquireMicrosoftToken);
}

/**
 * Runs once before the app renders. If the URL carries a sign-in answer from Microsoft, this takes the
 * access token and checks it with the server; a refusal is left as a message for the login page.
 */
export async function completeMicrosoftRedirect(): Promise<void> {
  if (hasMicrosoftSession()) activateMicrosoftSession(); // after a reload, keep the token fresh again
  if (!/[#&](code|error)=/.test(window.location.hash)) return;
  try {
    const { app } = await getApp();
    const result = await app.handleRedirectPromise({ navigateToLoginRequestUrl: false });    if (!result) return;
    app.setActiveAccount(result.account);
    setApiToken(result.accessToken, wantsRemember());
    activateMicrosoftSession();
    await fetchMe();
  } catch (e) {
    setApiToken(null);
    try {
      const body = (e as { body?: { error?: { code?: string } } }).body;
      sessionStorage.setItem(FLASH_KEY, body?.error?.code ?? 'SIGN_IN_FAILED');
    } catch {
      /* ignore */
    }
  }
}

export function takeSignInError(): string | null {
  try {
    const code = sessionStorage.getItem(FLASH_KEY);
    sessionStorage.removeItem(FLASH_KEY);
    return code;
  } catch {
    return null;
  }
}

/** Microsoft tokens cannot be ended by the server; drop MSAL's cached account and tokens here. */
export async function signOutMicrosoft(): Promise<void> {
  try {
    const { app } = await getApp();
    await app.clearCache();
  } catch {
    /* nothing to clear */
  }
  try {
    localStorage.removeItem(REMEMBER_KEY);
  } catch {
    /* ignore */
  }
  appPromise = null;
}
