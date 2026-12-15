import { useLayoutEffect, useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { paths } from '@/app/routes';
import { api, ApiError, describeApiError } from '@/shared/api/client';
import { useAuth } from './AuthContext';
import borekLogo from '@/assets/borek-logo.png';
import heroArt from '@/assets/login-hero.jpg';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { usePasswordReset } from './authConfig';
import './login.css';

const MIN_LENGTH = 12; // mirrors the backend's MIN_PASSWORD_LENGTH

/** The invite token travels in the URL fragment so it never reaches a server log; read it once. */
const readToken = () => new URLSearchParams(window.location.hash.slice(1)).get('token') ?? '';

interface LinkInfo {
  role: string;
  email: string;
  /** reset = the person asked for a new password or already has one; absent until the backend with it is deployed. */
  purpose?: 'invite' | 'reset';
}
/** The server refuses the link itself (used, replaced, expired, damaged), as opposed to a busy or unreachable server. */
const isDeadLink = (e: unknown) => e instanceof ApiError && (e.status === 400 || e.status === 422);

/** Landing page of an invite or reset link: choose a password, then sign in. */
export function SetPasswordPage() {
  const { t } = usePrefs();
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const fromInvitation = !!(useLocation().state as { fromInvitation?: boolean } | null)?.fromInvitation;
  const [token] = useState(readToken);
  const canReset = usePasswordReset();
  // Client contacts get the invitation screen first; staff and anyone resetting a password go straight to the form.
  const info = useQuery({
    queryKey: ['invite-role', token],
    queryFn: () => api<LinkInfo>('/auth/invite-info', { method: 'POST', body: JSON.stringify({ token }) }),
    enabled: !!token && !fromInvitation,
    retry: false,
    staleTime: Infinity,
  });
  const isClient = info.data?.role === 'client' || fromInvitation;
  const isReset = info.data?.purpose === 'reset';
  const signInPage = isClient ? paths.clientLogin : paths.login;
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<string | null>(token ? null : t('This link is invalid. Ask your administrator for a new one.'));
  const [busy, setBusy] = useState(false);
  const [expired, setExpired] = useState(false);

  useLayoutEffect(() => {
    const root = document.documentElement;
    const previous = root.dataset.theme;
    root.dataset.theme = 'light';
    return () => {
      if (previous) root.dataset.theme = previous;
    };
  }, []);

  if (info.data?.role === 'client' && !isReset && !fromInvitation) {
    return <Navigate to={{ pathname: paths.clientInvitationLink, hash: `#token=${token}` }} replace />;
  }
  if (token && !fromInvitation && info.isPending) return null;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (password.length < MIN_LENGTH) return setError(t('Use at least {n} characters.', { n: MIN_LENGTH }));
    if (password !== confirm) return setError(t('The passwords do not match.'));
    setError(null);
    setBusy(true);
    try {
      const { email } = await api<{ email: string }>('/auth/accept-invite', {
        method: 'POST',
        body: JSON.stringify({ token, password }),
      });
      // The new password ended this person's sessions on the server; end the one here too, or the sign-in page is skipped.
      if (user?.email.toLowerCase() === email.toLowerCase()) await signOut();
      navigate(signInPage, { replace: true, state: { email, passwordSaved: true } });
    } catch (err) {
      if (err instanceof ApiError && err.status === 400) setExpired(true);
      setError(describeApiError(err, t('Something went wrong. Please try again.')));
      setBusy(false);
    }
  };

  // Say so at once: nobody should think up a password for a link that no longer works.
  const dead = expired || isDeadLink(info.error);

  return (
    <div className="login-page">
      <div className="page">
        <section className="hero">
          <div className="art" aria-hidden="true" style={{ backgroundImage: `url(${heroArt})` }} />
          <div>
            <img className="logo" src={borekLogo} alt="Borek Solutions Group" />
            <div className="product">Borek Flow</div>
          </div>
        </section>

        <main className="panel">
          <div className="form-wrap" aria-busy={busy}>
            {dead && (
              <>
                <h2>{t('This link is no longer valid')}</h2>
                <p className="sub">{t('Your link has expired or has already been used. Request a new link to continue.')}</p>
                {canReset
                  ? <Link className="btn login" to={paths.forgotPassword} state={{ client: isClient }}>{t('Request a new link')}</Link>
                  : <p className="help">{t('Ask your workspace administrator for a new link.')}</p>}
                <p className="help">
                  <Link to={signInPage}>{t('Back to sign in')}</Link>
                </p>
              </>
            )}
            {!dead && <>
            <h2>{t(isReset ? 'Reset your password' : 'Set your password')}</h2>
            <p className="sub">
              {isReset ? t('Choose a new password for {email}.', { email: info.data?.email ?? '' }) : t('Choose a password to finish setting up your account.')}
            </p>

            <form noValidate onSubmit={(e) => void onSubmit(e)}>
              <div className="field">
                <label htmlFor="new-password">{t('New password')}</label>
                <input
                  id="new-password"
                  type="password"
                  autoComplete="new-password"
                  value={password}
                  disabled={busy || !token}
                  aria-describedby="new-password-hint"
                  onChange={(e) => setPassword(e.target.value)}
                />
                <p className="help" id="new-password-hint" style={{ marginTop: 6 }}>{t('Use at least {n} characters.', { n: MIN_LENGTH })}</p>
              </div>
              <div className="field">
                <label htmlFor="confirm-password">{t('Confirm password')}</label>
                <input
                  id="confirm-password"
                  type="password"
                  autoComplete="new-password"
                  value={confirm}
                  disabled={busy || !token}
                  onChange={(e) => setConfirm(e.target.value)}
                />
              </div>
              <button type="submit" className="btn login" disabled={busy || !token}>
                {busy ? t('Saving…') : t('Set password')}
              </button>
            </form>

            {error && (
              <div className="status error" role="alert">
                <span>{error}</span>
              </div>
            )}
            <p className="help">
              <Link to={signInPage}>{t('Back to sign in')}</Link>
            </p>
            </>}
          </div>
        </main>
      </div>
    </div>
  );
}
