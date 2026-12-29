import { useLayoutEffect, useState, type ReactNode } from 'react';
import { AuthHero } from '../AuthHero';
import { LOGIN_STRINGS } from '../loginStrings';
import { CLIENT_STRINGS, initialLang, type Lang } from './clientStrings';
import '../login.css';
import './clientAuth.css';

export function useClientLang() {
  const [lang] = useState<Lang>(initialLang);
  return { lang, t: CLIENT_STRINGS[lang] };
}

interface ShellProps {
  lang: Lang;
  /** The dark invitation layout (01-invitation.html). */
  invite?: boolean;
  /** Replaces the sentence under the hero title. */
  heroText?: string;
  children: ReactNode;
}

/** Brand panel plus content panel shared by every screen of the invite-based client flow. */
export function ClientAuthShell({ lang, invite, heroText, children }: ShellProps) {
  const t = LOGIN_STRINGS[lang];

  // Like the login page, these screens ignore the selected theme (the invitation is dark, the rest light); restore it on leave.
  useLayoutEffect(() => {
    const root = document.documentElement;
    const previous = root.dataset.theme;
    root.dataset.theme = invite ? 'dark' : 'light';
    return () => {
      if (previous) root.dataset.theme = previous;
    };
  }, [invite]);

  return (
    <div className={invite ? 'login-page invite' : 'login-page'}>
      <div className="page">
        <AuthHero title={t.heroTitle} text={heroText ?? t.heroText} />

        <main className="panel">
          <div className="form-wrap">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
