import { useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, Navigate, NavLink, useNavigate, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { initialsOf } from '@/features/projects/MemberPicker';
import { useMemberCandidates, useProjectMembers } from '@/features/tasks/tasksApi';
import { api, describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { useProjectContext } from './ProjectLayout';
import { STATUS_LABEL } from './projectUi';
import { useOrganisations } from '@/features/admin/organisationsApi';
import { parseApiError, useAddMember, useRemoveMember, useUpdateProject, type FieldErrors } from './projectsApi';
import { PROJECT_STATUSES, type Project, type ProjectInput, type ProjectStatus } from './types';
import './pmSettings.css';

const ROLE_LABEL: Record<string, string> = { pm: 'Project Manager', manager: 'Manager', developer: 'Developer', account_manager: 'Account Manager' };

/** Sub-navigation shared by both Settings pages (Figma "Settings"). */
function SettingsTabs({ project, className = 'set-tabs' }: { project: Project; className?: string }) {
  const { t } = usePrefs();
  return (
    <nav className={className} aria-label={t('Settings')}>
      <NavLink end to={paths.projectSettings(project.id)} className={({ isActive }) => (isActive ? 'active' : undefined)}>{t('Project details')}</NavLink>
      <NavLink to={paths.projectSettingsPeople(project.id)} className={({ isActive }) => (isActive ? 'active' : undefined)}>{t('People & access')}</NavLink>
      {project.type === 'external' && <NavLink to={paths.projectSettingsClients(project.id)} className={({ isActive }) => (isActive ? 'active' : undefined)}>{t('Client access')}</NavLink>}
    </nav>
  );
}

/** Settings → Edit project details (project-settings.html): general information, ownership and delivery schedule. */
export function ProjectSettingsPage() {
  const project = useProjectContext();
  const { user } = useAuth();
  const { t } = usePrefs();
  const navigate = useNavigate();
  const update = useUpdateProject(project.id);
  const clients = useOrganisations();
  const initial = {
    name: project.name,
    type: project.type ?? 'internal',
    status: project.status,
    description: project.description ?? '',
    client: project.client_organisation?.id ?? '',
    start_date: project.start_date ?? '',
    target_end_date: project.target_end_date ?? '',
  };
  const [form, setForm] = useState(initial);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState('');
  if (user?.role !== 'pm') return <Navigate to={paths.project(project.id)} replace />;

  const set = <K extends keyof typeof initial>(key: K, value: (typeof initial)[K]) => {
    setForm((f) => ({ ...f, [key]: value }));
    setErrors((e) => ({ ...e, [key]: '' }));
  };

  const onSubmit = (ev: FormEvent) => {
    ev.preventDefault();
    setFormError('');
    const found: FieldErrors = {};
    if (!form.name.trim()) found.name = t('Project name is required.');
    if (!form.start_date) found.start_date = t('Start date is required.');
    if (form.start_date && form.target_end_date && form.target_end_date < form.start_date) found.target_end_date = t('Target end date cannot be before the start date.');
    if (form.type === 'external' && !form.client) found.client = t('Choose a client for an external project.');
    setErrors(found);
    if (Object.keys(found).length) return;
    const input: Omit<ProjectInput, 'code'> = {
      name: form.name.trim(),
      description: form.description.trim() || null,
      status: form.status,
      start_date: form.start_date || null,
      target_end_date: form.target_end_date || null,
      type: form.type,
      category: project.category ?? null,
      priority: project.priority,
      client_organisation_id: form.type === 'external' ? form.client : null,
    };
    update.mutate(
      { input, version: project.version },
      {
        onSuccess: () => navigate(paths.project(project.id)),
        onError: (err) => {
          const parsed = parseApiError(err);
          setErrors(parsed.fields);
          setFormError(parsed.message);
        },
      },
    );
  };

  const err = (id: string) => errors[id] && <span className="ps-err">{errors[id]}</span>;

  return (
    <div className="ps">
      <SettingsTabs project={project} className="pa-subtabs" />
      <h2 className="ps-h2">{t('Edit project details')}</h2>
      <p className="ps-lead">{t('Update the project information, ownership and delivery schedule.')}</p>
      {formError && (
        <div className="form-alert" role="alert">
          {t(formError)}
        </div>
      )}
      <form
        onSubmit={onSubmit}
        onReset={() => {
          setForm(initial);
          setErrors({});
          setFormError('');
        }}
        noValidate
      >
        <div className="ps-grid">
          <section className="ps-card">
            <h3>{t('General information')}</h3>
            <p>{t('Keep the project name and description easy to recognise.')}</p>
            <label className="ps-f">
              {t('Project name')}
              <input value={form.name} maxLength={200} onChange={(e) => set('name', e.target.value)} aria-invalid={!!errors.name} />
              {err('name')}
            </label>
            <div className="ps-two">
              <label className="ps-f">
                {t('Project type')}
                <select value={form.type} onChange={(e) => set('type', e.target.value as 'internal' | 'external')}>
                  <option value="external">{t('External project')}</option>
                  <option value="internal">{t('Internal project')}</option>
                </select>
              </label>
              <label className="ps-f">
                {t('Project status')}
                <select value={form.status} onChange={(e) => set('status', e.target.value as ProjectStatus)}>
                  {PROJECT_STATUSES.map((s) => (
                    <option key={s} value={s}>
                      {t(STATUS_LABEL[s])}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="ps-f">
              {t('Description')}
              <textarea value={form.description} onChange={(e) => set('description', e.target.value)} />
            </label>
          </section>
          <div>
            <section className="ps-card">
              <h3>{t('Ownership')}</h3>
              <p>{t('Choose who is responsible for this project.')}</p>
              <label className="ps-f">
                {t('Project Manager')}
                <select value={user.id} disabled>
                  <option value={user.id}>{user.name}</option>
                </select>
              </label>
              <label className="ps-f">
                {t('Client organisation')}
                <select value={form.client} disabled={form.type === 'internal'} onChange={(e) => set('client', e.target.value)} aria-invalid={!!errors.client}>
                  <option value="">{t('Select client organisation')}</option>
                  {(clients.data?.items ?? []).map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name}
                    </option>
                  ))}
                </select>
                {err('client')}
              </label>
            </section>
            <section className="ps-card ps-sched">
              <h3>{t('Delivery schedule')}</h3>
              <p>{t('Set the planned start and target finish.')}</p>
              <div className="ps-two">
                <label className="ps-f">
                  {t('Start date')}
                  <input type="date" value={form.start_date} onChange={(e) => set('start_date', e.target.value)} aria-invalid={!!errors.start_date} />
                  {err('start_date')}
                </label>
                <label className="ps-f">
                  {t('Target finish')}
                  <input type="date" value={form.target_end_date} min={form.start_date || undefined} onChange={(e) => set('target_end_date', e.target.value)} aria-invalid={!!errors.target_end_date} />
                  {err('target_end_date')}
                </label>
              </div>
            </section>
            <div className="ps-actions">
              <button type="reset" className="ps-btn">
                {t('Cancel')}
              </button>
              <button type="submit" className="ps-btn primary" disabled={update.isPending}>
                {t(update.isPending ? 'Saving…' : 'Save changes')}
              </button>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
}

/** Settings → People & access: the project manager plus everyone assigned to the project. */
export function ProjectPeoplePage() {
  const project = useProjectContext();
  const { user } = useAuth();
  const { t } = usePrefs();
  const toast = useToast();
  const members = useProjectMembers(project.id);
  const removeMember = useRemoveMember(project.id);
  const addMember = useAddMember(project.id);
  const [adding, setAdding] = useState(false);
  const [search, setSearch] = useState('');
  const candidates = useMemberCandidates(search, adding);
  if (user?.role !== 'pm') return <Navigate to={paths.project(project.id)} replace />;

  const people = (members.data ?? []).filter((m) => m.user_id !== user.id);
  const total = people.length + 1;
  const taken = new Set([user.id, ...people.map((m) => m.user_id)]);
  const options = (candidates.data?.items ?? []).filter((u) => !taken.has(u.id));
  const remove = (userId: string) =>
    removeMember.mutate(userId, { onError: (e) => toast.error(describeApiError(e, t('Could not remove this person.'))) });
  const add = (userId: string) =>
    addMember.mutate(userId, { onError: (e) => toast.error(describeApiError(e, t('Could not add this person.'))) });

  const row = (id: string, name: string, role: string, access: string, you: boolean, tone?: string) => (
    <tr key={id}>
      <td>
        <div className="pa-who">
          <span className="pa-av" style={tone ? { color: tone } : undefined} aria-hidden="true">{initialsOf(name)}</span>
          <div>
            <strong>{you ? `${name} (${t('you')})` : <Link to={paths.projectMember(project.id, id)}>{name}</Link>}</strong>
            <small>{t('Internal')}</small>
          </div>
        </div>
      </td>
      <td>{t(role)}</td>
      <td>{t(access)}</td>
      <td><span className="pa-badge">{t('Active')}</span></td>
      <td>
        {you ? '—' : <button type="button" className="pa-remove" aria-label={`${t('Remove')} ${name}`} disabled={removeMember.isPending} onClick={() => remove(id)}>{t('Remove')}</button>}
      </td>
    </tr>
  );

  return (
    <div className="pa">
      <SettingsTabs project={project} className="pa-subtabs" />
      <div className="pa-head">
        <div>
          <h2>{t('People & access')}</h2>
          <p>{t('Manage the people involved in this project and what they can access.')}</p>
        </div>
        <button type="button" className="pa-btn" aria-expanded={adding} onClick={() => setAdding((a) => !a)}>{t('Add developer')}</button>
      </div>
      {adding && (
        <section className="card set-add" aria-label={t('Add developer')}>
          <input className="input" autoFocus autoComplete="off" placeholder={t('Search people and add members')} value={search} onChange={(e) => setSearch(e.target.value)} />
          <ul>
            {options.length === 0 && <li className="muted">{t(candidates.isPending ? 'Loading…' : 'No people found')}</li>}
            {options.map((u) => (
              <li key={u.id}>
                <span><b>{u.name}</b><small>{u.email} · {t(ROLE_LABEL[u.role] ?? u.role)}</small></span>
                <button type="button" className="btn secondary" disabled={addMember.isPending} onClick={() => add(u.id)}>{t('Add')}</button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {members.isPending ? (
        <LoadingState title={t('Loading people')} text={t('Fetching the project team.')} />
      ) : members.isError ? (
        <ErrorState title={t('We couldn’t load the team')} text={t('Check your connection and try again.')} onRetry={() => void members.refetch()} />
      ) : (
        <section className="pa-panel" aria-label={t('Project people')}>
          <div className="pa-top">
            {t('Project people')} <span className="pa-chip">{t(total === 1 ? '{n} person' : '{n} people', { n: total })}</span>
            <span className="pa-count">{t('{n} active members', { n: total })}</span>
          </div>
          <div className="pa-wrap">
            <table>
              <thead>
                <tr>
                  <th style={{ width: '24.1%' }}>{t('Person')}</th>
                  <th style={{ width: '17.3%' }}>{t('Project role')}</th>
                  <th style={{ width: '25.9%' }}>{t('Access')}</th>
                  <th style={{ width: '13.8%' }}>{t('Status')}</th>
                  <th>{t('Actions')}</th>
                </tr>
              </thead>
              <tbody>
                {row(user.id, user.name, 'Project Manager', 'Manage project', true)}
                {people.map((m) => row(m.user_id, m.name, 'Developer', 'Assigned project work', false, '#13795f'))}
              </tbody>
            </table>
          </div>
          <div className="pa-foot">{t(total === 1 ? '{n} person in this project' : '{n} people in this project', { n: total })}</div>
        </section>
      )}
    </div>
  );
}

/** Settings → People & access → a person: their project role and scope, read only (Figma "Member details"). */
export function ProjectMemberPage() {
  const project = useProjectContext();
  const { user } = useAuth();
  const { t } = usePrefs();
  const { userId } = useParams();
  const members = useProjectMembers(project.id);
  if (user?.role !== 'pm') return <Navigate to={paths.project(project.id)} replace />;

  const back = paths.projectSettingsPeople(project.id);
  if (members.isPending) return <LoadingState title={t('Loading people')} text={t('Fetching the project team.')} />;
  if (members.isError) return <ErrorState title={t('We couldn’t load the team')} text={t('Check your connection and try again.')} onRetry={() => void members.refetch()} />;

  const isYou = userId === user.id;
  const found = members.data.find((m) => m.user_id === userId);
  const name = isYou ? user.name : found?.name;
  if (!name) return <Navigate to={back} replace />;
  const lead = isYou; // the signed-in Project Manager owns the project; everyone else is a developer

  return (
    <div className="ma">
      <SettingsTabs project={project} className="pa-subtabs" />
      <h2 className="ma-title">{t('Member access details')}</h2>
      <section className="ma-card" aria-label={t('Member access details')}>
        <div className="ma-head">
          <span className="ma-av" aria-hidden="true">{initialsOf(name)}</span>
          <div><strong>{name}</strong><small>{t('Project member')}</small></div>
        </div>
        <h3>{t('Access details')}</h3>
        <dl className="ma-facts">
          <div><dt>{t('Role')}</dt><dd>{lead ? t('Project Manager') : t('Developer')}</dd></div>
          <div><dt>{t('Project access')}</dt><dd>{lead ? t('Manage project') : t('Project work')}</dd></div>
          <div><dt>{t('Membership')}</dt><dd>{t('Active')}</dd></div>
        </dl>
      </section>
      <Link className="ma-back" to={back}><span aria-hidden="true">←</span>{t('Back to members')}</Link>
    </div>
  );
}

interface Stakeholder { id: string; name: string; role_title: string | null; email: string | null }
const SQUARE = ['#4d46a8', '#13795f', '#144e94', '#a2461f'];

/** Settings → Client access (client-access.html): the client contacts listed for the project. */
export function ProjectClientAccessPage() {
  const project = useProjectContext();
  const { user } = useAuth();
  const { t } = usePrefs();
  const contacts = useQuery({ queryKey: ['stakeholders', project.id], queryFn: () => api<Stakeholder[]>(`/projects/${project.id}/stakeholders`) });
  if (user?.role !== 'pm') return <Navigate to={paths.project(project.id)} replace />;
  const list = contacts.data ?? [];

  return (
    <div className="ca">
      <SettingsTabs project={project} className="pa-subtabs" />
      <h2 className="ca-title">{t('Client access')}</h2>
      <p className="ca-sub">{t('{n} client contacts listed for this project. Internal project members are managed separately.', { n: list.length })}</p>
      {contacts.isPending ? (
        <LoadingState title={t('Loading contacts')} text={t('Fetching the client contacts.')} />
      ) : contacts.isError ? (
        <ErrorState title={t('We couldn’t load the contacts')} text={t('Check your connection and try again.')} onRetry={() => void contacts.refetch()} />
      ) : (
        <section className="ca-panel" aria-label={t('Client contacts')}>
          <header><span>{t('Client contacts')} ({list.length})</span><span>{t('CONTACT EMAIL')}</span></header>
          <ul>
            {list.map((c, i) => (
              <li key={c.id}>
                <div className="pa-who">
                  <span className="ca-sq" style={{ background: SQUARE[i % SQUARE.length] }} aria-hidden="true">{initialsOf(c.name)}</span>
                  <div><strong>{c.name}</strong><small>{t('Client contact')}</small></div>
                </div>
                <div>
                  <small className="ca-k">{t('EMAIL')}</small>
                  <div className="ca-v" style={c.email ? undefined : { color: '#5f6479' }}>{c.email || t('Not provided')}</div>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
