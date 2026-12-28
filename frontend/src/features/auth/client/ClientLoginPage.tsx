import { useEffect, useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { homeFor, paths } from '@/app/routes';
import { useAuth } from '../AuthContext';
import { usePasswordReset } from '../authConfig';
import { errorCode, InvalidCredentialsError, NoAccessError, signInWithPassword } from '../authService';
import type { User } from '../types';
import { PasswordInput } from '../PasswordInput';
import { ClientAuthShell, useClientLang } from './ClientAuthShell';
import { useInvitation } from './useInvitation';

type View = 'default' | 'error' | 'signing-in' | 'no-access' | 'unavailable';
type FieldErrors = { email?: string; password?: string };

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Sign-in for invited clients: same credentials flow as staff, with invitation context and a way to create an account. */
export function ClientLoginPage() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from;
  const { lang, changeLang, t, login } = useClientLang();
  const invitation = useInvitation();
  const canReset = usePasswordReset();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [remember, setRemember] = useState(false);
  const [view, setView] = useState<View>('default');
  const [errors, setErrors] = useState<FieldErrors>({});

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
      setView(e instanceof NoAccessError ? 'no-access' : errorCode(e) === 'SIGN_IN_UNAVAILABLE' ? 'unavailable' : 'error');
      if (e instanceof InvalidCredentialsError) setErrors({});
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
    <ClientAuthShell lang={lang} busy={busy} help={login.help} onLangChange={changeLang}>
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
          <PasswordInput
            id="password"
            showLabel={login.showPassword}
            hideLabel={login.hidePassword}
            autoComplete="current-password"
            value={password}
            disabled={busy}
            aria-invalid={errors.password ? true : undefined}
            aria-describedby={errors.password ? 'pw-err' : undefined}
            onChange={(e) => setPassword(e.target.value)}
          />
          {errors.password && <p className="field-err" id="pw-err">{errors.password}</p>}
          {canReset && <Link className="forgot" to={paths.forgotPassword} state={{ email }}>{t.forgot}</Link>}
        </div>
        <label className="check">
          <input type="checkbox" checked={remember} disabled={busy} onChange={(e) => setRemember(e.target.checked)} /> {login.keepSignedIn}
        </label>
        <button type="submit" className="btn login" disabled={busy}>
          {busy ? login.signingIn : login.login}
        </button>
      </form>

      {view === 'error' && (
        <div className="status error" role="alert">
          <strong>{login.errorTitle}</strong>
          <span>{login.errorText}</span>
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
          <strong>{login.errorTitle}</strong>
          <span>{t.signInUnavailable}</span>
        </div>
      )}
      {busy && (
        <div className="progress" role="progressbar" aria-label={login.signingIn}>
          <span />
        </div>
      )}
    </ClientAuthShell>
  );
}
