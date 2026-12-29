import { useEffect, useLayoutEffect, useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { landingFor, paths } from '@/app/routes';
import { useAuth } from './AuthContext';
import { useAuthConfig } from './authConfig';
import { errorCode, InvalidCredentialsError, NoAccessError, signInWithPassword } from './authService';
import { startMicrosoftSignIn, takeSignInError } from './microsoft';
import type { User } from './types';
import { AuthHero } from './AuthHero';
import { LangSwitch } from './LangSwitch';
import { PasswordInput } from './PasswordInput';
import { writeCookie } from '@/shared/prefs/cookies';
import { LOGIN_STRINGS, initialLang, type Lang } from './loginStrings';
import './login.css';

type View = 'default' | 'error' | 'signing-in' | 'no-access' | 'use-microsoft' | 'use-password' | 'unavailable';
type FieldErrors = { email?: string; password?: string };

function viewForCode(code: string | undefined): View {
  if (code === 'USE_MICROSOFT_SIGN_IN') return 'use-microsoft';
  if (code === 'USE_PASSWORD_SIGN_IN') return 'use-password';
  if (code === 'SIGN_IN_UNAVAILABLE') return 'unavailable';
  return 'error';
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** The one sign-in page, for staff and clients. */
export function LoginPage() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const state = useLocation().state as { from?: string; email?: string } | null;

  // Someone who has just set a password starts with their address filled in.
  const [email, setEmail] = useState(state?.email ?? '');
  const [password, setPassword] = useState('');
  const [remember, setRemember] = useState(false);
  const [view, setView] = useState<View>('default');
  const [errors, setErrors] = useState<FieldErrors>({});
  const [lang, setLang] = useState<Lang>(initialLang);
  const t = LOGIN_STRINGS[lang];
  const config = useAuthConfig();
  // Until the server has answered, show only what is always safe: the password form.
  const showPassword = config.data?.password_sign_in ?? true;
  const showMicrosoft = config.data?.microsoft_sign_in === true;
  const showForgot = showPassword && config.data?.password_reset === true;

  const changeLang = (l: Lang) => {
    setLang(l);
    writeCookie('lang', l);
    document.documentElement.lang = l;
  };

  // The login screen is always light, whatever theme is selected; restore it on leave.
  useLayoutEffect(() => {
    const root = document.documentElement;
    const previous = root.dataset.theme;
    root.dataset.theme = 'light';
    return () => {
      if (previous) root.dataset.theme = previous;
    };
  }, []);

  const busy = view === 'signing-in';

  // Coming back from Microsoft with a refusal (for example a client account) leaves a code behind.
  useEffect(() => {
    const code = takeSignInError();
    if (code) setView(viewForCode(code));
  }, []);

  const finish = (user: User) => {
    signIn(user);
    navigate(landingFor(user.role, state?.from), { replace: true });
  };

  const run = async (action: () => Promise<User>) => {
    setView('signing-in');
    try {
      finish(await action());
    } catch (e) {
      setView(e instanceof NoAccessError ? 'no-access' : viewForCode(errorCode(e)));
      if (e instanceof InvalidCredentialsError) setErrors({});
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const next: FieldErrors = {};
    if (!EMAIL_RE.test(email)) next.email = t.emailInvalid;
    if (!password) next.password = t.passwordRequired;
    setErrors(next);
    if (next.email || next.password) {
      setView('error');
      return;
    }
    void run(() => signInWithPassword(email, password, remember));
  };

  const onMicrosoft = async () => {
    setView('signing-in');
    try {
      await startMicrosoftSignIn(remember); // leaves the page; the answer is handled when Microsoft sends the browser back
    } catch {
      setView('unavailable');
    }
  };

  return (
    <div className="login-page">
      <div className="page">
        <AuthHero title={t.heroTitle} text={t.heroText} />

        <main className="panel">
          <LangSwitch lang={lang} onChange={changeLang} />
          <div className="form-wrap" aria-busy={busy}>
            <h2>{t.welcome}</h2>
            <p className="sub">
              {t.sub}
            </p>

            {showMicrosoft && (
              <button type="button" className="btn microsoft" disabled={busy} onClick={() => void onMicrosoft()}>
                <span className="ms" aria-hidden="true">
                  <svg viewBox="0 0 21 21" width="18" height="18" focusable="false">
                    <rect x="0" y="0" width="10" height="10" fill="#F25022" />
                    <rect x="11" y="0" width="10" height="10" fill="#7FBA00" />
                    <rect x="0" y="11" width="10" height="10" fill="#00A4EF" />
                    <rect x="11" y="11" width="10" height="10" fill="#FFB900" />
                  </svg>
                </span>
                {t.microsoft}
              </button>
            )}

            {showPassword && showMicrosoft && <p className="alt"><span>{t.or}</span></p>}

            {showPassword && (
            <form noValidate onSubmit={onSubmit}>
              <div className="field">
                <label htmlFor="email">{t.email}</label>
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
                {errors.email && (
                  <p className="field-err" id="email-err">
                    {errors.email}
                  </p>
                )}
              </div>
              <div className="field">
                <label htmlFor="password">{t.password}</label>
                <PasswordInput
                  id="password"
                  showLabel={t.showPassword}
                  hideLabel={t.hidePassword}
                  autoComplete="current-password"
                  value={password}
                  disabled={busy}
                  aria-invalid={errors.password ? true : undefined}
                  aria-describedby={errors.password ? 'pw-err' : undefined}
                  onChange={(e) => setPassword(e.target.value)}
                />
                {errors.password && (
                  <p className="field-err" id="pw-err">
                    {errors.password}
                  </p>
                )}
                {showForgot && <Link className="forgot" to={paths.forgotPassword} state={{ email }}>{t.forgot}</Link>}
              </div>
              <label className="check">
                <input type="checkbox" checked={remember} disabled={busy} onChange={(e) => setRemember(e.target.checked)} /> {t.keepSignedIn}
              </label>
              <button type="submit" className="btn login" disabled={busy}>
                {busy ? t.signingIn : t.login}
              </button>
            </form>
            )}

            {view === 'error' && (
              <div className="status error" role="alert">
                <strong>{t.errorTitle}</strong>
                <span>{t.errorText}</span>
              </div>
            )}
            {view === 'no-access' && (
              <div className="status" role="alert">
                <strong>{t.noAccessTitle}</strong>
                <span>{t.noAccessText}</span>
              </div>
            )}
            {view === 'use-microsoft' && (
              <div className="status error" role="alert">
                <strong>{t.useMicrosoftTitle}</strong>
                <span>{t.useMicrosoftText}</span>
              </div>
            )}
            {view === 'use-password' && (
              <div className="status error" role="alert">
                <strong>{t.usePasswordTitle}</strong>
                <span>{t.usePasswordText}</span>
              </div>
            )}
            {view === 'unavailable' && (
              <div className="status error" role="alert">
                <strong>{t.unavailableTitle}</strong>
                <span>{t.unavailableText}</span>
              </div>
            )}
            {busy && (
              <div className="progress" role="progressbar" aria-label={t.signingIn}>
                <span />
              </div>
            )}
          </div>
          <p className="help">{t.help}</p>
        </main>
      </div>
    </div>
  );
}
