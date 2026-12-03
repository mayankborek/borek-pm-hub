import { Link, Navigate, useParams } from 'react-router-dom';
import { paths, withInvitation } from '@/app/routes';
import { ClientAuthShell, useClientLang } from './ClientAuthShell';
import { InvitationUnavailableError } from './clientAuthService';
import { useInvitation } from './useInvitation';

const formatDate = (iso: string, lang: string) =>
  new Date(iso).toLocaleDateString(lang === 'de' ? 'de-DE' : 'en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });

/** 01 · Invitation: the landing page of the emailed link. */
export function ClientInvitePage() {
  const params = useParams();
  // The emailed link keeps the token after `#`; /client/invitation/<token> is kept for the dev preview.
  const token = params.token ?? new URLSearchParams(window.location.hash.slice(1)).get('token') ?? '';
  const { lang, t } = useClientLang();
  const invitation = useInvitation(token);

  if (invitation.error instanceof InvitationUnavailableError) {
    return <Navigate to={paths.clientAccessUnavailable} replace />;
  }
  const data = invitation.data;

  return (
    <ClientAuthShell lang={lang} invite heroText={t.inviteHero}>
      {invitation.isError ? (
        <p className="body" role="alert">{t.loadFailed}</p>
      ) : !data ? (
        <p className="body" role="status">{t.loading}</p>
      ) : (
        <>
          <h1 className="title">{t.inviteTitle}</h1>
          <h2 className="project">{data.organisationName}</h2>
          <p className="body">{t.inviteBody(data.inviterName)}</p>
          <section className="card" aria-label={t.invitationDetails}>
            <p className="label">{t.invitedAccount}</p>
            <p className="value">{data.email}</p>
            <p className="meta">{t.inviteMeta(data.roleLabel, formatDate(data.expiresAt, lang))}</p>
          </section>
          <div className="stack">
            <Link className="btn primary" to={{ pathname: paths.setPassword, hash: `#token=${token}` }} state={{ fromInvitation: true }}>{t.openInvitation}</Link>
            <Link className="btn outline" to={paths.clientLogin}>{t.openPrevious}</Link>
          </div>
        </>
      )}
    </ClientAuthShell>
  );
}

/** Clients never use Microsoft: an old create-account or account-ready link goes on to setting a password (with the invitation) or to sign-in. */
export function ClientCreateAccountPage() {
  const invitation = useInvitation();
  if (invitation.token) return <Navigate to={{ pathname: paths.setPassword, hash: `#token=${invitation.token}` }} state={{ fromInvitation: true }} replace />;
  return <Navigate to={paths.clientLogin} replace />;
}

/** 04 · Access unavailable: expired, revoked or unknown invitation. */
export function ClientAccessUnavailablePage() {
  const { lang, t } = useClientLang();
  const invitation = useInvitation();

  return (
    <ClientAuthShell lang={lang}>
      <h2 className="title">{t.unavailableTitle}</h2>
      <p className="body">{t.unavailableBody}</p>
      <Link className="btn" to={withInvitation(paths.clientLogin, invitation.token)}>{t.useInvitedAccount}</Link>
      <p className="note">{t.requestNew}</p>
    </ClientAuthShell>
  );
}
