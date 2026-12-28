import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { Icon } from '@/features/client/icons';
import {
  ASSIGNABLE_ROLES,
  ROLE_LABEL,
  useAdminUsers,
  useCreateUser,
  useNewInvite,
  useSetUserActive,
  useUpdateUser,
  type AdminUser,
  type AssignableRole,
  type CreatedUser,
  type StatusFilter,
} from './adminApi';
import { useOrganisations } from './organisationsApi';
import { useAuthConfig } from '@/features/auth/authConfig';
import { ConfirmModal, EMAIL_RE, Field, MicrosoftAccountModal, Modal, ShareLinkModal, initials } from './AdminUi';
import '@/features/dashboard/dashboardTabs.css';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/pmList.css';
import './adminList.css';

/** Segmented role filter: label, backend role ('' = everyone). */
const ROLE_SEG: [string, string][] = [
  ['All users', ''],
  ['Developer', 'developer'],
  ['Project Manager', 'pm'],
  ['Account Manager', 'account_manager'],
  ['Manager', 'manager'],
  ['Administrator', 'admin'],
  ['Client contact', 'client'],
];

const STATUS_OPTIONS: [StatusFilter, string][] = [
  ['active', 'Active'],
  ['inactive', 'Deactivated'],
  ['all', 'Everyone'],
];

const today = () => new Date().toISOString().slice(0, 10);

export const organisationOf = (u: AdminUser) => u.organisation?.name ?? (u.role === 'client' ? 'Client organisation' : 'Borek Solutions');

export function UsersTabs({ active }: { active: 'employees' | 'organisations' }) {
  const { t } = usePrefs();
  const items = [
    { to: paths.adminUsers, label: 'Employees', on: active === 'employees' },
    { to: paths.adminOrganisations, label: 'Client organisations', on: active === 'organisations' },
  ];
  return (
    <nav className="dash-tabs" aria-label={t('Users')}>
      {items.map((i) => (
        <Link key={i.to} to={i.to} className={i.on ? 'on' : undefined} aria-current={i.on ? 'page' : undefined}>{t(i.label)}</Link>
      ))}
    </nav>
  );
}

export function AdminUsersPage() {
  const { t } = usePrefs();
  const navigate = useNavigate();
  const { userId } = useParams();
  const [q, setQ] = useState('');
  const [role, setRole] = useState('');
  const [status, setStatus] = useState<StatusFilter>('active');
  const [adding, setAdding] = useState<'employee' | 'invite' | null>(null);
  const [link, setLink] = useState<CreatedUser | null>(null);

  const list = useAdminUsers('', role, status);
  const all = list.data?.items ?? [];
  // Counts per role come from the unfiltered list, so they show only when that list is complete (one page holds 100).
  const everyone = useAdminUsers('', '', status).data;
  const countable = everyone && everyone.total <= everyone.items.length ? everyone.items : undefined;
  const users = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return all;
    return all.filter((u) => [u.name, u.email, organisationOf(u)].some((v) => v.toLowerCase().includes(needle)));
  }, [all, q]);
  const filtered = q.trim() !== '' || role !== '' || status !== 'active';
  const clearFilters = () => {
    setQ('');
    setRole('');
    setStatus('active');
  };
  const selected = userId ? all.find((u) => u.id === userId) : undefined;

  return (
    <main className="bf-content admin-list pm-list">
      <div className="bf-head">
        <h1>{t('Users')}</h1>
        <div className="bf-row">
          <button type="button" className="bf-btn" onClick={() => setAdding('invite')}>{t('Invite new member')}</button>
          <button type="button" className="bf-btn primary" onClick={() => setAdding('employee')}>{t('Add member')}</button>
        </div>
      </div>
      <UsersTabs active="employees" />

      <section className="workdesk-list" aria-label={t('User directory')}>
        <div className="workdesk-controls">
          <div className="workdesk-views" role="group" aria-label={t('Role')}>
            {ROLE_SEG.map(([label, value]) => (
              <button key={label} type="button" aria-pressed={role === value} onClick={() => setRole(value)}>
                {t(label)}
                {countable && <span>{value ? countable.filter((u) => u.role === value).length : countable.length}</span>}
              </button>
            ))}
          </div>
          <div className="pm-list-tools">
            <label className="workdesk-search">
              <Icon name="search" />
              <input
                type="search"
                placeholder={t('Search name, email or organisation')}
                aria-label={t('Search name, email or organisation')}
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
            </label>
            <select value={status} aria-label={t('Filter by status')} onChange={(e) => setStatus(e.target.value as StatusFilter)}>
              {STATUS_OPTIONS.map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
            </select>
          </div>
        </div>

        {list.isError && (
          <p className="bf-error" role="alert">
            {describeApiError(list.error, t('We couldn’t load users'))}{' '}
            <button type="button" className="bf-link" onClick={() => list.refetch()}>{t('Retry')}</button>
          </p>
        )}
        {list.isPending && <div className="workdesk-empty" role="status">{t('Loading users')}</div>}
        {list.data && !users.length && (
          <div className="workdesk-empty">
            <h3>{t('No users match your search.')}</h3>
            {filtered && <button type="button" onClick={clearFilters}>{t('Clear filters')}</button>}
          </div>
        )}
        {users.length > 0 && (
          <div className="pm-list-scroll">
            <table aria-busy={list.isFetching}>
              <thead>
                <tr>
                  <th scope="col">{t('Name')}</th>
                  <th scope="col">{t('Role')}</th>
                  <th scope="col">{t('Organisation')}</th>
                  <th scope="col">{t('Status')}</th>
                  <td />
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id} className={u.is_active ? undefined : 'is-off'}>
                    <th scope="row">
                      <div className="bf-person">
                        <span className="bf-av" aria-hidden="true">{initials(u.name)}</span>
                        <div><Link to={paths.adminUser(u.id)}>{u.name}</Link><small>{u.email}</small></div>
                      </div>
                    </th>
                    <td>{t(u.role === 'client' ? 'Client contact' : ROLE_LABEL[u.role] ?? u.role)}</td>
                    <td>{organisationOf(u)}</td>
                    <td>
                      <span className={`workdesk-status${!u.is_active ? '' : u.invite_pending ? ' is-warn' : ' is-done'}`}>
                        <i aria-hidden="true" />{t(!u.is_active ? 'Inactive' : u.invite_pending ? 'Invited' : 'Active')}
                      </span>
                    </td>
                    <td className="go"><Icon name="arrow" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {adding === 'employee' && <NewEmployeeModal onClose={() => setAdding(null)} onCreated={(c) => { setAdding(null); setLink(c); }} />}
      {adding === 'invite' && <InviteMemberModal onClose={() => setAdding(null)} onCreated={(c) => { setAdding(null); setLink(c); }} />}
      {selected && <AccountModal key={selected.id} user={selected} onClose={() => navigate(paths.adminUsers)} onLink={setLink} />}
      {link && (link.invite
        ? <ShareLinkModal name={link.user.name} email={link.user.email} url={link.invite.url} expiresAt={link.invite.expires_at} emailed={link.invite.emailed} onClose={() => setLink(null)} />
        : <MicrosoftAccountModal name={link.user.name} email={link.user.email} onClose={() => setLink(null)} />)}
    </main>
  );
}

function NewEmployeeModal({ onClose, onCreated }: { onClose: () => void; onCreated: (c: CreatedUser) => void }) {
  const { t } = usePrefs();
  const create = useCreateUser();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<AssignableRole>('developer');
  const [jobTitle, setJobTitle] = useState('');
  const [joinDate, setJoinDate] = useState(today());
  const [tried, setTried] = useState(false);
  const [error, setError] = useState('');

  const errors = {
    name: name.trim() ? '' : 'Enter a name.',
    email: EMAIL_RE.test(email.trim()) ? '' : 'Enter a valid email address.',
  };

  const save = async () => {
    setTried(true);
    setError('');
    if (errors.name || errors.email) return;
    try {
      onCreated(await create.mutateAsync({ name: name.trim(), email: email.trim(), role, join_date: joinDate || null, job_title: jobTitle.trim() || null }));
    } catch (e) {
      setError(describeApiError(e, t('That didn’t work. Try again.')));
    }
  };

  return (
    <Modal title="New employee" onClose={onClose} onSubmit={save}>
      <p className="bf-muted" style={{ marginTop: 6 }}>{t('Create an employee account and assign a role.')}</p>
      <div className="two">
        <Field label="Full name" error={tried ? errors.name : ''}>
          <input className="bf-input" type="text" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} autoComplete="off" />
        </Field>
        <Field label="Work email" error={tried ? errors.email : ''}>
          <input className="bf-input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={320} autoComplete="off" />
        </Field>
      </div>
      <Field label="Role">
        <select value={role} onChange={(e) => setRole(e.target.value as AssignableRole)}>
          {ASSIGNABLE_ROLES.map((r) => <option key={r} value={r}>{t(ROLE_LABEL[r])}</option>)}
        </select>
      </Field>
      <div className="two">
        <Field label="Job title">
          <input className="bf-input" type="text" value={jobTitle} onChange={(e) => setJobTitle(e.target.value)} maxLength={100} autoComplete="off" />
        </Field>
        <Field label="Join date">
          <input className="bf-input" type="date" value={joinDate} onChange={(e) => setJoinDate(e.target.value)} />
        </Field>
      </div>
      {error && <p className="bf-error" role="alert">{error}</p>}
      <div className="foot">
        <button type="button" className="bf-btn" onClick={onClose}>{t('Cancel')}</button>
        <button type="submit" className="bf-btn primary" disabled={create.isPending}>{t('Create employee')}</button>
      </div>
    </Modal>
  );
}

/**
 * Creates a developer account. Its sign-in link is emailed (or shown once when the server cannot email); while Microsoft
 * sign-in is on, staff get no link and sign in with Microsoft instead.
 */
function InviteMemberModal({ onClose, onCreated }: { onClose: () => void; onCreated: (c: CreatedUser) => void }) {
  const { t } = usePrefs();
  const create = useCreateUser();
  const microsoftOn = useAuthConfig().data?.microsoft_sign_in === true;
  const [email, setEmail] = useState('');
  const [tried, setTried] = useState(false);
  const [error, setError] = useState('');
  const emailError = EMAIL_RE.test(email.trim()) ? '' : 'Enter a valid email address.';

  const save = async () => {
    setTried(true);
    setError('');
    if (emailError) return;
    const address = email.trim();
    const name = address.split('@')[0].split(/[._-]+/).filter(Boolean).map((w) => w[0].toUpperCase() + w.slice(1)).join(' ');
    try {
      onCreated(await create.mutateAsync({ name: name || address, email: address, role: 'developer' }));
    } catch (e) {
      setError(describeApiError(e, t('That didn’t work. Try again.')));
    }
  };

  return (
    <Modal title="Invite new member" width={480} onClose={onClose} onSubmit={save}>
      <p className="bf-muted" style={{ margin: '8px 0' }}>{t(microsoftOn ? 'Create the account. They sign in with Microsoft using this email address.' : 'Send a sign-in link to the member’s email address.')}</p>
      <Field label="Email address" error={tried ? emailError : ''}>
        <input className="bf-input" type="email" placeholder="new.member@example.com" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={320} autoComplete="off" />
      </Field>
      {error && <p className="bf-error" role="alert">{error}</p>}
      <div className="bf-row" style={{ justifyContent: 'flex-end', marginTop: 16 }}>
        <button type="button" className="bf-btn" onClick={onClose}>{t('Cancel')}</button>
        <button type="submit" className="bf-btn primary" disabled={create.isPending}>{t('Send invitation')}</button>
      </div>
    </Modal>
  );
}

function AccountModal({ user, onClose, onLink }: { user: AdminUser; onClose: () => void; onLink: (c: CreatedUser) => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const update = useUpdateUser();
  const setActive = useSetUserActive();
  const newInvite = useNewInvite();
  const orgs = useOrganisations().data?.items ?? [];
  const microsoftOn = useAuthConfig().data?.microsoft_sign_in === true;

  const client = user.role === 'client';
  // Sign-in links: clients always; staff only while Microsoft sign-in is off (S2), and never once linked to Microsoft.
  const canMakeLink = !user.microsoft_sign_in && (client || !microsoftOn);
  const [name, setName] = useState(user.name);
  const [email, setEmail] = useState(user.email);
  const [role, setRole] = useState(user.role);
  const [jobTitle, setJobTitle] = useState(user.job_title ?? '');
  const [joinDate, setJoinDate] = useState(user.join_date ?? '');
  const [tried, setTried] = useState(false);
  const [error, setError] = useState('');
  const [confirming, setConfirming] = useState(false);

  const errors = {
    name: name.trim() ? '' : 'Enter a name.',
    email: EMAIL_RE.test(email.trim()) ? '' : 'Enter a valid email address.',
  };
  const busy = update.isPending || setActive.isPending || newInvite.isPending;
  const fail = (e: unknown) => setError(describeApiError(e, t('That didn’t work. Try again.')));
  const looksAfter = user.role === 'account_manager' ? orgs.filter((o) => o.account_managers.some((m) => m.id === user.id)).map((o) => o.name) : [];

  const save = async () => {
    setTried(true);
    setError('');
    if (errors.name || errors.email) return;
    try {
      await update.mutateAsync({
        id: user.id,
        name: name.trim(),
        email: email.trim(),
        join_date: joinDate || null,
        job_title: jobTitle.trim(),
        role: role as AssignableRole,
      });
      toast.success('User updated.');
      onClose();
    } catch (e) {
      fail(e);
    }
  };

  const toggle = async () => {
    setConfirming(false);
    setError('');
    try {
      await setActive.mutateAsync({ id: user.id, active: !user.is_active });
      toast.success(user.is_active ? 'User deactivated.' : 'User activated.');
    } catch (e) {
      fail(e);
    }
  };

  const signIn = async () => {
    setError('');
    try {
      onLink(await newInvite.mutateAsync(user.id));
    } catch (e) {
      fail(e);
    }
  };

  return (
    <>
    <Modal title="Account details" onClose={onClose} onSubmit={client ? undefined : save}>
      <div className="bf-who-row">
        <span className="bf-badge">{initials(user.name)}</span>
        {user.name}
        <span className="bf-pill">{t(user.is_active ? 'Active' : 'Inactive')}</span>
      </div>
      <Field label="Full name" error={tried ? errors.name : ''}>
        <input className="bf-input" type="text" value={name} readOnly={client} onChange={(e) => setName(e.target.value)} maxLength={200} autoComplete="off" />
      </Field>
      <Field label="Work email" error={tried ? errors.email : ''}>
        <input className="bf-input" type="email" value={email} readOnly={client} onChange={(e) => setEmail(e.target.value)} maxLength={320} autoComplete="off" />
      </Field>
      {!client && (
        <>
          <Field label="Role">
            <select value={role} onChange={(e) => setRole(e.target.value)}>
              {!ASSIGNABLE_ROLES.includes(role as AssignableRole) && <option value={role}>{t(ROLE_LABEL[role] ?? role)}</option>}
              {ASSIGNABLE_ROLES.map((r) => <option key={r} value={r}>{t(ROLE_LABEL[r])}</option>)}
            </select>
          </Field>
          {user.role === 'account_manager' && (
            <div className="bf-field">
              {t('Clients they look after')}<br />
              <span className="bf-pill" style={{ marginTop: 6, fontWeight: 600, padding: '7px 13px' }}>{looksAfter.join(' · ') || '–'}</span>
            </div>
          )}
          <div className="two">
            <Field label="Job title">
              <input className="bf-input" type="text" value={jobTitle} onChange={(e) => setJobTitle(e.target.value)} maxLength={100} autoComplete="off" />
            </Field>
            <Field label="Join date">
              <input className="bf-input" type="date" value={joinDate} onChange={(e) => setJoinDate(e.target.value)} />
            </Field>
          </div>
        </>
      )}
      <div className="bf-acc">
        <span>{t('Account access')}</span>
        <button type="button" className="bf-btn danger" disabled={busy} onClick={user.is_active ? () => setConfirming(true) : toggle}>{t(user.is_active ? 'Deactivate' : 'Activate')}</button>
        {canMakeLink && <button type="button" className="bf-btn" disabled={busy} onClick={signIn}>{t('Manage sign-in')}</button>}
      </div>
      {error && <p className="bf-error" role="alert">{error}</p>}
      <div className="foot">
        <button type="button" className="bf-btn" onClick={onClose}>{t('Cancel')}</button>
        {!client && <button type="submit" className="bf-btn primary" disabled={busy}>{t('Save changes')}</button>}
      </div>
    </Modal>
      {confirming && (
        <ConfirmModal
          title="Deactivate?"
          text="Deactivating this account suspends project access. You can activate it again later."
          confirm="Deactivate"
          onConfirm={toggle}
          onCancel={() => setConfirming(false)}
        />
      )}
    </>
  );
}
