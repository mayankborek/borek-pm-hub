import { useState, type FormEvent, type ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { SETTING_COPY, useMyProfile, useNotificationSettings, useSetNotificationSetting, useUpdatePhone } from './meApi';
import { SecuritySection } from './SecuritySection';
import './pmAccount.css';

const NAV: [string, string][] = [
  [paths.profile, 'My profile'],
  [paths.pmSecurity, 'Security'],
  [paths.pmNotifications, 'Notifications'],
  [paths.pmPreferences, 'Preferences'],
];

/** Account settings frame for the Project Manager: a left menu and one panel, inside the PM shell. */
function Frame({ title, sub, children }: { title: string; sub: string; children: ReactNode }) {
  const { t } = usePrefs();
  return (
    <div className="pma">
      <h2 className="pma-h2">{t('Account settings')}</h2>
      <p className="pma-lead">{t('Manage your profile and preferences')}</p>
      <div className="pma-grid">
        <nav className="pma-nav" aria-label={t('Settings')}>
          <small>{t('Settings')}</small>
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end className={({ isActive }) => (isActive ? 'active' : undefined)}>
              {t(label)}
            </NavLink>
          ))}
        </nav>
        <section className="pma-card">
          <h3>{t(title)}</h3>
          <p className="pma-sub">{t(sub)}</p>
          {children}
        </section>
      </div>
    </div>
  );
}

function Switch({ on, label, onToggle }: { on: boolean; label: string; onToggle: () => void }) {
  return <button type="button" role="switch" className="pma-switch" aria-checked={on} aria-label={label} onClick={onToggle} />;
}

export function PmProfilePage() {
  const { user } = useAuth();
  const { t } = usePrefs();
  const toast = useToast();
  const profile = useMyProfile();
  const updatePhone = useUpdatePhone();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  if (!user) return null;

  const phone = profile.data?.phone ?? '';
  const initials = user.name.split(' ').map((p) => p.charAt(0)).join('').slice(0, 2).toUpperCase();

  const save = (ev?: FormEvent) => {
    ev?.preventDefault();
    updatePhone.mutate(draft.trim(), {
      onSuccess: () => {
        setEditing(false);
        toast.success(t('Profile updated'));
      },
      onError: (e) => toast.error(describeApiError(e, t('That didn’t work. Try again.'))),
    });
  };

  return (
    <Frame title="My profile" sub="Your account identity and contact details.">
      {profile.isError ? (
        <ErrorState title={t('We couldn’t load your profile')} text={t('Check your connection and try again.')} onRetry={() => void profile.refetch()} />
      ) : (
        <form onSubmit={save} noValidate>
          <div className="pma-id">
            <span className="pma-avatar" aria-hidden="true">{initials}</span>
            <div>
              <h4>{user.name}</h4>
              <p>{t('Project Manager')} · Borek Solutions</p>
            </div>
            {editing ? (
              <div className="pma-row-actions">
                <button type="button" className="pma-btn" onClick={() => setEditing(false)}>{t('Cancel')}</button>
                <button type="submit" className="pma-btn primary" disabled={updatePhone.isPending}>{t(updatePhone.isPending ? 'Saving…' : 'Save changes')}</button>
              </div>
            ) : (
              <button type="button" className="pma-btn primary" disabled={!profile.data} onClick={() => { setDraft(phone); setEditing(true); }}>{t('Edit profile')}</button>
            )}
          </div>
          <h5 className="pma-h5">{t('Contact details')}</h5>
          <div className="pma-fields">
            <div className="pma-field"><span>{t('Email address')}</span><div>{user.email}</div></div>
            <div className="pma-field"><span>{t('Workspace · Read only')}</span><div>Borek Solutions</div></div>
            <div className="pma-field">
              <label htmlFor="pma-phone">{t('Phone number')}</label>
              {editing ? <input id="pma-phone" type="tel" autoComplete="tel" maxLength={40} value={draft} onChange={(e) => setDraft(e.target.value)} /> : <div>{phone || '–'}</div>}
            </div>
          </div>
        </form>
      )}
    </Frame>
  );
}

export function PmSecurityPage() {
  return (
    <Frame title="Security" sub="Manage your password and current session.">
      <SecuritySection />
    </Frame>
  );
}

export function PmNotificationsPage() {
  const { t } = usePrefs();
  const toast = useToast();
  const settings = useNotificationSettings();
  const set = useSetNotificationSetting();
  return (
    <Frame title="Notifications" sub="Choose which project updates you receive.">
      {settings.isPending && <LoadingState title={t('Loading…')} text="" />}
      {settings.isError && <ErrorState title={t('We couldn’t load your notification settings')} text={describeApiError(settings.error, t('Check your connection and try again.'))} onRetry={() => void settings.refetch()} />}
      <div className="pma-list">
        {(settings.data ?? []).map(({ key, enabled }) => {
          const [name, text] = SETTING_COPY[key] ?? [key, ''];
          return (
            <div className="pma-setting" key={key}>
              <div>
                <h4>{t(name)}</h4>
                <p>{t(text)}</p>
              </div>
              <div className="pma-ctl">
                <span>{enabled ? t('On') : t('Off')}</span>
                <Switch
                  on={enabled}
                  label={t(name)}
                  onToggle={() => set.mutate({ key, enabled: !enabled }, { onError: (e) => toast.error(describeApiError(e, t('That didn’t work. Try again.'))) })}
                />
              </div>
            </div>
          );
        })}
      </div>
    </Frame>
  );
}

export function PmPreferencesPage() {
  const { lang, setLang, theme, setTheme, t } = usePrefs();
  const dark = theme === 'dark';
  return (
    <Frame title="Preferences" sub="Set the language and appearance for your account.">
      <h5 className="pma-h5">{t('Preferred language')}</h5>
      <p className="pma-sub">{t('Used throughout the app.')}</p>
      <div className="pma-field pma-narrow">
        <select aria-label={t('Preferred language')} value={lang} onChange={(e) => setLang(e.target.value === 'de' ? 'de' : 'en')}>
          <option value="en">English (EN)</option>
          <option value="de">Deutsch (DE)</option>
        </select>
      </div>
      <hr className="pma-hr" />
      <div className="pma-line">
        <div>
          <h5 className="pma-h5">{t('Dark theme')}</h5>
          <p className="pma-sub">{t('Choose light or dark theme.')}</p>
        </div>
        <Switch on={dark} label={t('Dark theme')} onToggle={() => setTheme(dark ? 'light' : 'dark')} />
      </div>
    </Frame>
  );
}
