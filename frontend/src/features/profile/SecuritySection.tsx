import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { paths } from '@/app/routes';
import { api } from '@/shared/api/client';
import { useAuth } from '@/features/auth/AuthContext';
import { usePasswordReset } from '@/features/auth/authConfig';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import './securitySection.css';

type Which = 'reset' | 'logout';

/** Modal built on <dialog> (account-security.html). Escape closes it natively; a click on the backdrop closes it too. */
function SecDialog({ open, title, text, onClose, children }: { open: boolean; title: string; text: string; onClose: () => void; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} className="sec-dialog" aria-labelledby={`sec-${title}`} onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}>
      <h2 id={`sec-${title}`}>{title}</h2>
      <p>{text}</p>
      <div className="sec-actions">{children}</div>
    </dialog>
  );
}

/** Security section shared by every role (account-security.html): password reset box, then the current session. */
export function SecuritySection() {
  const { user, signOut } = useAuth();
  const { t } = usePrefs();
  const navigate = useNavigate();
  const [open, setOpen] = useState<Which | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ text: string; error?: boolean }>({ text: '' });
  const resetAvailable = usePasswordReset();
  if (!user) return null;
  // Microsoft accounts have no password here, and a reset needs the server to be able to send email.
  const showReset = resetAvailable && user.signInMethod === 'password';

  const show = (w: Which) => {
    setStatus({ text: '' });
    setOpen(w);
  };

  const sendReset = async () => {
    setBusy(true);
    try {
      // Same answer whether or not the address has an account.
      await api<void>('/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email: user.email }) });
      setStatus({ text: t('If an account exists for this email, you’ll receive a password reset link.') });
    } catch {
      setStatus({ text: t('We couldn’t send the link. Try again in a moment.'), error: true });
    } finally {
      setBusy(false);
      setOpen(null);
    }
  };

  const logOut = () => void signOut().then(() => navigate(paths.login, { replace: true }));

  return (
    <div className="sec">
      {showReset && (<>
      <div className="sec-password">
        <h3>{t('Password')}</h3>
        <p className="sec-d">{t('Start a secure password reset for your account.')}</p>
        <div className="sec-box">
          <div>
            <strong>{t('Password')}</strong>
            <span>{t('Reset your sign-in password.')}</span>
          </div>
          <button type="button" className="sec-primary" onClick={() => show('reset')}>{t('Reset password')}</button>
        </div>
      </div>
      <hr />
      </>)}
      <div className="sec-session">
        <div>
          <h3>{t('Current session')}</h3>
          <p className="sec-d">{t('End your current session on this device.')}</p>
        </div>
        <button type="button" className="sec-logout" onClick={() => show('logout')}>{t('Log out')}</button>
      </div>
      <p className={status.error ? 'sec-status err' : 'sec-status'} role="status">{status.text}</p>

      {showReset && <SecDialog open={open === 'reset'} title={t('Reset your password')} text={t('We’ll start a secure password reset for your account.')} onClose={() => setOpen(null)}>
        <button type="button" className="sec-secondary" onClick={() => setOpen(null)}>{t('Close')}</button>
        <button type="button" className="sec-primary" disabled={busy} onClick={() => void sendReset()}>{t(busy ? 'Sending…' : 'Send reset instructions')}</button>
      </SecDialog>}
      <SecDialog open={open === 'logout'} title={t('Log out?')} text={t('This ends your current session on this device.')} onClose={() => setOpen(null)}>
        <button type="button" className="sec-secondary" onClick={() => setOpen(null)}>{t('Cancel')}</button>
        <button type="button" className="sec-primary" onClick={logOut}>{t('Log out')}</button>
      </SecDialog>
    </div>
  );
}
