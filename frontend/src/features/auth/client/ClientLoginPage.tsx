import { useEffect, useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { homeFor, paths } from '@/app/routes';
import { useAuth } from '../AuthContext';
import { usePasswordReset } from '../authConfig';
import { describeApiError, ApiError } from '@/shared/api/client';
import { errorCode, InvalidCredentialsError, NoAccessError, signInWithPassword } from '../authService';
import type { User } from '../types';
import { ClientAuthShell, useClientLang } from './ClientAuthShell';
import { useInvitation } from './useInvitation';

type View = 'default' | 'error' | 'signing-in' | 'no-access' | 'unavailable' | 'too-many' | 'staff';
type FieldErrors = { email?: string; password?: string };

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const eyeProps = { viewBox: '0 0 20 20', fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, strokeLinejoin: 'round', strokeLinecap: 'round', 'aria-hidden': true } as const;

/** Sign-in for invited clients: same credentials flow as staff, with invitation context and a way to create an account. */
export function ClientLoginPage() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const state = useLocation().state as { from?: string; email?: string; passwordSaved?: boolean } | null;
  const from = state?.from;
  const { lang, changeLang, t, login } = useClientLang();
  const invitation = useInvitation();
  const canReset = usePasswordReset();

  const [email, setEmail] = useState(state?.email ?? '');
  const [password, setPassword] = useState('');
  const [remember, setRemember] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [view, setView] = useState<View>('default');
  const [errors, setErrors] = useState<FieldErrors>({});
  const [wait, setWait] = useState('');

  // Start from the invited address, without overwriting something the person already typed.
  const invitedEmail = invitation.data?.email;
  useEffect(() => {
    if (invitedEmail) setEmail((current) => current || invitedEmail);
  }, [invitedEmail]);

  const busy = view === 'signing-in';

  const finish = (user: User) => {
    signIn(user);
    navigate(from ?? homeFor(user.role), { replace: true });
  };

  const run = async (action: () => Promise<User>) => {
    setView('signing-in');
    try {
      finish(await action());
    } catch (e) {
      setErrors({});
      // "Check your details" only when the details are the problem: not for a full rate limit, a server error or no network.
      if (e instanceof NoAccessError) setView('no-access');
      else if (e instanceof InvalidCredentialsError) setView('error');
      else if (errorCode(e) === 'USE_MICROSOFT_SIGN_IN') setView('staff');
      else if (e instanceof ApiError && e.status === 429) {
        setWait(describeApiError(e, t.signInUnavailable));
        setView('too-many');
      } else setView('unavailable');
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const next: FieldErrors = {};
    if (!EMAIL_RE.test(email)) next.email = login.emailInvalid;
    if (!password) next.password = login.passwordRequired;
    setErrors(next);
    if (next.email || next.password) {
      setView('error');
      return;
    }
    void run(() => signInWithPassword(email, password, remember));
  };

  return (
    <ClientAuthShell lang={lang} busy={busy} help={login.help}>
      <h2>{login.welcome}</h2>
      <p className="sub">{login.sub}</p>

      <form noValidate onSubmit={onSubmit}>
        <div className="field">
          <label htmlFor="email">{login.email}</label>
          <input
            id="email"
            type="email"
            placeholder="name@company.com"
            autoComplete="username"
            value={email}
            disabled={busy}
            aria-invalid={errors.email ? true : undefined}
            aria-describedby={errors.email ? 'email-err' : undefined}
            onChange={(e) => setEmail(e.target.value)}
          />
          {errors.email && <p className="field-err" id="email-err">{errors.email}</p>}
        </div>
        <div className="field">
          <label htmlFor="password">{login.password}</label>
          <div className="pw">
            <input
              id="password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              value={password}
              disabled={busy}
              aria-invalid={errors.password ? true : undefined}
              aria-describedby={errors.password ? 'pw-err' : undefined}
              onChange={(e) => setPassword(e.target.value)}
            />
            <button
              type="button"
              className="pw-toggle"
              aria-label={showPassword ? t.hidePassword : t.showPassword}
              aria-pressed={showPassword}
              onClick={() => setShowPassword((s) => !s)}
            >
              {showPassword ? (
                <svg {...eyeProps}>
                  <path d="M8.2 4.4A8.6 8.6 0 0 1 10 4.17C15.3 4.17 18.33 10 18.33 10a14.6 14.6 0 0 1-2.6 3.4M5.5 5.9A14.4 14.4 0 0 0 1.67 10S4.7 15.83 10 15.83c1.1 0 2.1-.25 3-.62" />
                  <path d="M8.2 8.2a2.5 2.5 0 0 0 3.6 3.6M2.5 2.5l15 15" />
                </svg>
              ) : (
                <svg {...eyeProps}>
                  <path d="M1.67 10S4.7 4.17 10 4.17 18.33 10 18.33 10 15.3 15.83 10 15.83 1.67 10 1.67 10Z" />
                  <circle cx="10" cy="10" r="2.5" />
                </svg>
              )}
            </button>
          </div>
          {errors.password && <p className="field-err" id="pw-err">{errors.password}</p>}
        </div>
        <button type="submit" className="btn login" disabled={busy}>
          {busy ? login.signingIn : login.login}
        </button>
        <div className="options">
          <label className="check">
            <input type="checkbox" checked={remember} disabled={busy} onChange={(e) => setRemember(e.target.checked)} /> {login.keepSignedIn}
          </label>
          {canReset && <Link to={paths.forgotPassword} state={{ email, client: true }}>{t.forgot}</Link>}
        </div>
      </form>

      {view === 'default' && state?.passwordSaved && (
        <div className="status" role="status">
          <strong>{t.passwordSaved}</strong>
          <span>{t.signInNow}</span>
        </div>
      )}
      {view === 'error' && (
        <div className="status error" role="alert">
          <strong>{login.errorTitle}</strong>
          {!errors.email && !errors.password && <span>{t.signInFailed}</span>}
        </div>
      )}
      {view === 'staff' && (
        <div className="status" role="alert">
          <strong>{t.staffAccount}</strong>
          <Link to={paths.login}>{t.staffSignIn}</Link>
        </div>
      )}
      {view === 'too-many' && (
        <div className="status error" role="alert">
          <strong>{wait}</strong>
        </div>
      )}
      {view === 'no-access' && (
        <div className="status" role="alert">
          <strong>{login.noAccessTitle}</strong>
          <span>{login.noAccessText}</span>
        </div>
      )}
      {view === 'unavailable' && (
        <div className="status error" role="alert">
          <strong>{t.signInUnavailable}</strong>
        </div>
      )}
      {busy && (
        <div className="progress" role="progressbar" aria-label={login.signingIn}>
          <span />
        </div>
      )}

      <hr />
      <div className="lang">
        <h3>{login.language}</h3>
        <a href="?lang=en" onClick={(e) => { e.preventDefault(); changeLang('en'); }}>English</a>
        <a href="?lang=de" onClick={(e) => { e.preventDefault(); changeLang('de'); }}>Deutsch</a>
      </div>
    </ClientAuthShell>
  );
}
