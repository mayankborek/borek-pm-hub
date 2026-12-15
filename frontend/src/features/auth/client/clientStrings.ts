import { initialLang, type Lang } from '../loginStrings';

export { initialLang };
export type { Lang };

interface ClientStrings {
  loading: string;
  loadFailed: string;
  // invitation
  inviteTitle: string;
  inviteBody: (inviter: string) => string;
  invitedAccount: string;
  inviteMeta: (role: string, expires: string) => string;
  openInvitation: string;
  openPrevious: string;
  inviteHero: string;
  invitationDetails: string;
  // create account
  // account ready
  // unavailable
  unavailableTitle: string;
  unavailableBody: string;
  useInvitedAccount: string;
  requestNew: string;
  // sign in
  forgot: string;
  signInUnavailable: string;
  signInFailed: string;
  staffAccount: string;
  staffSignIn: string;
  passwordSaved: string;
  signInNow: string;
  showPassword: string;
  hidePassword: string;
}

const en: ClientStrings = {
  loading: 'Loading…',
  loadFailed: 'We could not load your invitation. Try again in a moment.',
  inviteTitle: 'You’re invited to Borek Flow',
  inviteBody: (inviter) => `${inviter} invited you to review requirements, published progress and the product preview.`,
  invitedAccount: 'Invited account',
  inviteMeta: (role, expires) => `${role} · Expires ${expires}`,
  openInvitation: 'Open invitation',
  openPrevious: 'Open previous invitation',
  inviteHero: 'A shared space to review project delivery, published reports and agreed changes.',
  invitationDetails: 'Invitation details',
  unavailableTitle: 'Access unavailable',
  unavailableBody: 'This invitation has expired or access is no longer available.',
  useInvitedAccount: 'Use the invited account',
  requestNew: 'To get a new invitation, contact the person who invited you.',
  forgot: 'Forgot password?',
  signInUnavailable: 'Sign-in is unavailable right now. Try again in a moment.',
  signInFailed: 'Email or password is not correct. Try again, or use “Forgot password?”.',
  staffAccount: 'This is a Borek team account.',
  staffSignIn: 'Go to the team sign-in',
  passwordSaved: 'Password saved',
  signInNow: 'Sign in with your new password.',
  showPassword: 'Show password',
  hidePassword: 'Hide password',
};

const de: ClientStrings = {
  loading: 'Wird geladen…',
  loadFailed: 'Ihre Einladung konnte nicht geladen werden. Versuchen Sie es gleich noch einmal.',
  inviteTitle: 'Sie wurden zu Borek Flow eingeladen',
  inviteBody: (inviter) =>
    `${inviter} hat Sie eingeladen, Anforderungen, veröffentlichte Fortschritte und die Produktvorschau zu prüfen.`,
  invitedAccount: 'Eingeladenes Konto',
  inviteMeta: (role, expires) => `${role} · Läuft ab am ${expires}`,
  openInvitation: 'Einladung öffnen',
  openPrevious: 'Frühere Einladung öffnen',
  inviteHero: 'Ein gemeinsamer Raum, um Projektlieferung, veröffentlichte Berichte und vereinbarte Änderungen zu prüfen.',
  invitationDetails: 'Einladungsdetails',
  unavailableTitle: 'Zugriff nicht verfügbar',
  unavailableBody: 'Diese Einladung ist abgelaufen oder der Zugriff ist nicht mehr verfügbar.',
  useInvitedAccount: 'Eingeladenes Konto verwenden',
  requestNew: 'Für eine neue Einladung wenden Sie sich an die einladende Person.',
  forgot: 'Passwort vergessen?',
  signInUnavailable: 'Die Anmeldung ist derzeit nicht verfügbar. Versuchen Sie es gleich noch einmal.',
  signInFailed: 'E-Mail oder Passwort ist nicht korrekt. Versuchen Sie es erneut oder nutzen Sie „Passwort vergessen?“.',
  staffAccount: 'Dies ist ein Konto des Borek-Teams.',
  staffSignIn: 'Zur Anmeldung für das Team',
  passwordSaved: 'Passwort gespeichert',
  signInNow: 'Melden Sie sich mit Ihrem neuen Passwort an.',
  showPassword: 'Passwort anzeigen',
  hidePassword: 'Passwort verbergen',
};

export const CLIENT_STRINGS: Record<Lang, ClientStrings> = { en, de };
