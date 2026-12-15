import { useEffect, useLayoutEffect, useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { homeFor, paths } from '@/app/routes';
import { useAuth } from './AuthContext';
import { useAuthConfig } from './authConfig';
import { errorCode, InvalidCredentialsError, NoAccessError, signInWithPassword } from './authService';
import { startMicrosoftSignIn, takeSignInError } from './microsoft';
import type { User } from './types';
import borekLogo from '@/assets/borek-logo.png';
import heroArt from '@/assets/login-hero.jpg';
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

export function LoginPage() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from;

  const [email, setEmail] = useState('');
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

  // Back from the Microsoft page can restore this page as it was left ("Signing in..." with disabled buttons).
  useEffect(() => {
    const onShow = (e: PageTransitionEvent) => {
      if (e.persisted) setView('default');
    };
    window.addEventListener('pageshow', onShow);
    return () => window.removeEventListener('pageshow', onShow);
  }, []);

  const finish = (user: User) => {
    signIn(user);
    navigate(from ?? homeFor(user.role), { replace: true });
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
    } catch (e) {
      console.error('Microsoft sign-in could not start', e);
      setView('unavailable');
    }
  };

  return (
    <div className="login-page">
      <div className="page">
        <section className="hero">
          <div className="art" aria-hidden="true" style={{ backgroundImage: `url(${heroArt})` }} />
          <div>
            <img className="logo" src={borekLogo} alt="Borek Solutions Group" />
            <div className="product">Borek Flow</div>
          </div>
          <div className="copy">
            <h1>{t.heroTitle}</h1>
            <p>{t.heroText}</p>
          </div>
        <footer>{t.footer}</footer>
        </section>

        <main className="panel">
          <div className="form-wrap" aria-busy={busy}>
            <h2>{t.welcome}</h2>
            <p className="sub">
              {t.sub}
            </p>

            {showMicrosoft && (
              <button type="button" className="btn" disabled={busy} onClick={() => void onMicrosoft()}>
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

            {showPassword && showMicrosoft && <p className="alt">{t.or}</p>}

            {showPassword && (
            <form noValidate onSubmit={onSubmit}>
              <div className="field">
                <label htmlFor="email">{t.email}</label>
                <input
                  id="email"
                  type="email"
                  placeholder="name@borek.com"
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
                <input
                  id="password"
                  type="password"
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
              </div>
              <button type="submit" className="btn login" disabled={busy}>
                {busy ? t.signingIn : t.login}
              </button>
              <label className="check">
                <input type="checkbox" checked={remember} disabled={busy} onChange={(e) => setRemember(e.target.checked)} /> {t.keepSignedIn}
              </label>
              {showForgot && (
                <p className="help forgot">
                  <Link to={paths.forgotPassword} state={{ email }}>{t.forgot}</Link>
                </p>
              )}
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

            <hr />
            <div className="lang">
              <h3>{t.language}</h3>
              <a href="?lang=en" onClick={(e) => { e.preventDefault(); changeLang('en'); }}>English</a>
              <a href="?lang=de" onClick={(e) => { e.preventDefault(); changeLang('de'); }}>Deutsch</a>
            </div>
          </div>
          <p className="help">{t.help}</p>
        </main>
      </div>
    </div>
  );
}
