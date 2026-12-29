import { useState, type FormEvent, type ReactNode } from 'react';
import { useAuth } from '@/features/auth/AuthContext';
import { useClientPortal } from '@/features/client/clientPortalApi';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { SETTING_COPY, useMyProfile, useNotificationSettings, useSetNotificationSetting, useUpdatePhone } from './meApi';
import { SecuritySection } from './SecuritySection';
import './account.css';

const ROLE: Record<string, string> = { admin: 'Administrator', developer: 'Developer', pm: 'Project Manager', manager: 'Manager', account_manager: 'Account Manager', client: 'Client' };

/** Account settings of every role: every section on one page. */
export function AccountSettingsPage() {
  const { t } = usePrefs();
  return (
    <div className="acct">
      <h1>{t('Account settings')}</h1>
      <p className="acct-lead">{t('Manage your profile and preferences')}</p>
      <div className="acct-cols">
        <div>
          <ProfileSection />
          <Card title="Security" sub="Manage your password and current session.">
            <SecuritySection />
          </Card>
        </div>
        <div>
          <PreferencesSection />
          <NotificationsSection />
        </div>
      </div>
    </div>
  );
}

function Card({ title, sub, children }: { title: string; sub: string; children: ReactNode }) {
  const { t } = usePrefs();
  return (
    <section className="acct-card">
      <header>
        <h2>{t(title)}</h2>
        <p>{t(sub)}</p>
      </header>
      {children}
    </section>
  );
}

/** The client's own organisation. A component of its own: staff have no client portal to read it from. */
function OrganisationName() {
  return <>{useClientPortal().data?.organisation || '–'}</>;
}

function ProfileSection() {
  const { user } = useAuth();
  const { t } = usePrefs();
  const toast = useToast();
  const profile = useMyProfile();
  const updatePhone = useUpdatePhone();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  if (!user) return null;

  const phone = profile.data?.phone ?? '';
  const words = user.name.split(' ').filter(Boolean);
  const initials = (words.length > 1 ? words[0][0] + words[1][0] : user.name.slice(0, 2)).toUpperCase();
  const role = t(ROLE[user.role] ?? user.role);

  const save = (ev: FormEvent) => {
    ev.preventDefault();
    updatePhone.mutate(draft.trim(), {
      onSuccess: () => {
        setEditing(false);
        toast.success(t('Profile updated'));
      },
      onError: (e) => toast.error(describeApiError(e, t('That didn’t work. Try again.'))),
    });
  };

  return (
    <section className="acct-card">
      <header className="acct-id">
        <span className="acct-avatar" aria-hidden="true">{initials}</span>
        <div>
          <h2>{user.name}</h2>
          <p>{role} · {user.role === 'client' ? <OrganisationName /> : 'Borek Solutions'}</p>
        </div>
      </header>
        {profile.isError ? (
          <ErrorState title={t('We couldn’t load your profile')} text={t('Check your connection and try again.')} onRetry={() => void profile.refetch()} />
        ) : (
          <div className="acct-rows">
            <div className="acct-row">
              <span className="acct-label">{t('Email address')}</span>
              <span className="acct-value">{user.email}</span>
              <span className="acct-note">{t('Read only')}</span>
            </div>
            {editing ? (
              <form className="acct-row" onSubmit={save} onKeyDown={(e) => e.key === 'Escape' && setEditing(false)} noValidate>
                <label className="acct-label" htmlFor="acct-phone">{t('Phone number')}</label>
                <input id="acct-phone" type="tel" autoComplete="tel" autoFocus maxLength={40} value={draft} onChange={(e) => setDraft(e.target.value)} />
                <span className="acct-actions">
                  <button type="button" className="acct-btn" onClick={() => setEditing(false)}>{t('Cancel')}</button>
                  <button type="submit" className="acct-btn primary" disabled={updatePhone.isPending}>{t(updatePhone.isPending ? 'Saving…' : 'Save')}</button>
                </span>
              </form>
            ) : (
              <div className="acct-row">
                <span className="acct-label">{t('Phone number')}</span>
                <span className={phone ? 'acct-value' : 'acct-value empty'}>{phone || t(profile.isPending ? 'Loading…' : 'Not set')}</span>
                <button type="button" className="acct-btn" disabled={!profile.data} aria-label={`${t(phone ? 'Edit' : 'Add')}: ${t('Phone number')}`} onClick={() => { setDraft(phone); setEditing(true); }}>
                  {t(phone ? 'Edit' : 'Add')}
                </button>
              </div>
            )}
            <div className="acct-row">
              <span className="acct-label">{t(user.role === 'client' ? 'Organisation' : 'Workspace')}</span>
              <span className="acct-value">{user.role === 'client' ? <OrganisationName /> : 'Borek Solutions'}</span>
              <span className="acct-note">{t('Read only')}</span>
            </div>
          </div>
        )}
    </section>
  );
}

function NotificationsSection() {
  const { t } = usePrefs();
  const toast = useToast();
  const settings = useNotificationSettings();
  const set = useSetNotificationSetting();
  if (settings.isPending || settings.data?.length === 0) return null; // developers have no topics to choose from
  return (
    <Card title="Notifications" sub="Choose which project updates you receive.">
      {settings.isError && <ErrorState title={t('We couldn’t load your notification settings')} text={describeApiError(settings.error, t('Check your connection and try again.'))} onRetry={() => void settings.refetch()} />}
      <div className="acct-rows">
        {(settings.data ?? []).map(({ key, enabled }) => {
          const [name, text] = SETTING_COPY[key] ?? [key, ''];
          return (
            <label className="acct-setting" key={key}>
              <span>
                <strong>{t(name)}</strong>
                <small>{t(text)}</small>
              </span>
              <input
                type="checkbox"
                role="switch"
                className="acct-switch"
                checked={enabled}
                onChange={(e) => set.mutate({ key, enabled: e.target.checked }, { onError: (err) => toast.error(describeApiError(err, t('That didn’t work. Try again.'))) })}
              />
            </label>
          );
        })}
      </div>
    </Card>
  );
}

function PreferencesSection() {
  const { lang, setLang, theme, setTheme, t } = usePrefs();
  return (
    <Card title="Preferences" sub="Set the language and appearance for your account.">
      <div className="acct-pref">
        <h3>{t('Preferred language')}</h3>
        <div className="acct-seg" role="radiogroup" aria-label={t('Preferred language')}>
          {([['en', 'English'], ['de', 'Deutsch']] as const).map(([value, label]) => (
            <label key={value}>
              <input type="radio" name="acct-lang" checked={lang === value} onChange={() => setLang(value)} />
              <span lang={value}>{label}</span>
            </label>
          ))}
        </div>
      </div>
      <div className="acct-pref stack">
        <h3>{t('Appearance')}</h3>
        <div className="acct-themes" role="radiogroup" aria-label={t('Appearance')}>
          {([['light', 'Light'], ['dark', 'Dark']] as const).map(([value, label]) => (
            <label key={value}>
              <input type="radio" name="acct-theme" checked={theme === value} onChange={() => setTheme(value)} />
              <i className={`acct-preview is-${value}`} aria-hidden="true"><b /><b /><b /></i>
              <span>{t(label)}</span>
            </label>
          ))}
        </div>
      </div>
    </Card>
  );
}
