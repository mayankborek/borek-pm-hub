import { useLayoutEffect, useState, type FormEvent } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { paths } from '@/app/routes';
import { api, ApiError, describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useAuthConfig } from './authConfig';
import borekLogo from '@/assets/borek-logo.png';
import heroArt from '@/assets/login-hero.jpg';
import './login.css';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Password recovery (Figma "Profile and recovery"): ask for the work email, then tell the person to check the inbox. */
export function ForgotPasswordPage() {
  const { t } = usePrefs();
  const from = useLocation().state as { email?: string; client?: boolean } | null;
  const prefill = from?.email ?? '';
  const signInPage = from?.client ? paths.clientLogin : paths.login;
  const [email, setEmail] = useState(prefill);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const config = useAuthConfig();
  // Not offered until the server can send the email.
  const unavailable = config.isSuccess && config.data.password_reset !== true;

  useLayoutEffect(() => {
    const root = document.documentElement;
    const previous = root.dataset.theme;
    root.dataset.theme = 'light';
    return () => {
      if (previous) root.dataset.theme = previous;
    };
  }, []);

  const send = async () => {
    setBusy(true);
    try {
      // The answer is the same whether or not the address has an account.
      await api<void>('/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email: email.trim() }) });
      setSent(true);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 429 ? describeApiError(e, t('Too many attempts.')) : t('We couldn’t send the link. Try again in a moment.'));
    } finally {
      setBusy(false);
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!EMAIL_RE.test(email.trim())) return setError(t('Enter a valid email address.'));
    setError('');
    void send();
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
        </section>

        <main className="panel">
          <div className="form-wrap" aria-busy={busy}>
            {unavailable ? (
              <>
                <h2>{t('Password reset isn’t available')}</h2>
                <p className="sub">{t('Ask your workspace administrator for a new sign-in link.')}</p>
              </>
            ) : sent ? (
              <>
                <h2>{t('Check your email')}</h2>
                <p className="sub">{t('If an account exists for this email, you’ll receive a password reset link.')}</p>
                <div className="note">
                  <b>{t('Check your inbox and spam folder.')}</b>
                  {t('Use the most recent email to reset your password. The link works once and expires after an hour.')}
                </div>
                <button type="button" className="btn login" disabled={busy} onClick={() => void send()}>
                  {busy ? t('Sending...') : t('Resend reset link')}
                </button>
                {error && <p className="field-err" role="alert">{error}</p>}
              </>
            ) : (
              <>
                <h2>{t('Forgot password?')}</h2>
                <p className="sub">{t('Enter your work email and we’ll send you a link to reset your password.')}</p>
                <form noValidate onSubmit={onSubmit}>
                  <div className="field">
                    <label htmlFor="forgot-email">{t('Work email *')}</label>
                    <input
                      id="forgot-email"
                      type="email"
                      placeholder="name@borek.com"
                      autoComplete="email"
                      value={email}
                      disabled={busy}
                      aria-invalid={error ? true : undefined}
                      aria-describedby={error ? 'forgot-err' : undefined}
                      onChange={(e) => {
                        setEmail(e.target.value);
                        setError('');
                      }}
                    />
                    {error && <p className="field-err" id="forgot-err" role="alert">{error}</p>}
                  </div>
                  <button type="submit" className="btn login" disabled={busy || !!error}>
                    {busy ? t('Sending...') : t('Send reset link')}
                  </button>
                </form>
              </>
            )}
            <Link className="back-link" to={signInPage}>← {t('Back to sign in')}</Link>
            {/* Clients never sign in with Microsoft. */}
            {!from?.client && (
              <p className="help" style={{ marginTop: 32 }}>
                <b style={{ display: 'block', marginBottom: 8 }}>{t('Using a Microsoft company account?')}</b>
                {t('Manage your password through your organization.')}
              </p>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
