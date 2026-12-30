import { useRef, useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, Navigate, NavLink, useNavigate, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { initialsOf } from '@/features/projects/MemberPicker';
import { useMemberCandidates, useProjectMembers } from '@/features/tasks/tasksApi';
import { ApiError, api, describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { useProjectContext } from './ProjectLayout';
import { STATUS_LABEL } from './projectUi';
import { parseApiError, projectKeys, useAddMember, useRemoveMember, useUpdateProject } from './projectsApi';
import { PROJECT_STATUSES, type Project, type ProjectStatus } from './types';
import { LockIcon } from '@/features/preProjects/OfferNotes';
import '@/features/tasks/taskDetail.css';
import './pmSettings.css';

const ROLE_LABEL: Record<string, string> = { pm: 'Project Manager', manager: 'Manager', developer: 'Developer', account_manager: 'Account Manager' };

/** Sub-navigation shared by both Settings pages (Figma "Settings"). */
function SettingsTabs({ project, className = 'set-tabs' }: { project: Project; className?: string }) {
  const { t } = usePrefs();
  return (
    <nav className={className} aria-label={t('Settings')}>
      <NavLink end to={paths.projectSettings(project.id)} className={({ isActive }) => (isActive ? 'active' : undefined)}>{t('Project details')}</NavLink>
      <NavLink to={paths.projectSettingsPeople(project.id)} className={({ isActive }) => (isActive ? 'active' : undefined)}>{t('People & access')}</NavLink>
    </nav>
  );
}

/** Mirrors the backend rule (`clean_project_code`). */
const CODE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,19}$/;
const CODE_RULE = '2 to 20 characters: letters, digits, “_” or “-”.';
const errorCode = (err: unknown) => (err instanceof ApiError ? (err.body as { error?: { code?: string } } | undefined)?.error?.code : undefined);

/** Settings → Project details: read-only once the project exists, except its code and status. */
export function ProjectSettingsPage() {
  const project = useProjectContext();
  const { user } = useAuth();
  const { t } = usePrefs();
  const navigate = useNavigate();
  const update = useUpdateProject(project.id);
  const qc = useQueryClient();
  // Only what was changed here: the rest follows the project when it loads again.
  const [edit, setEdit] = useState<{ code?: string; status?: ProjectStatus }>({});
  const [error, setError] = useState('');
  const [codeError, setCodeError] = useState('');
  const codeInput = useRef<HTMLInputElement>(null);
  const saving = useRef(false);
  if (user?.role !== 'pm') return <Navigate to={paths.project(project.id)} replace />;

  const typed = edit.code?.trim().toUpperCase() ?? project.code;
  const status = edit.status ?? project.status;
  const input = { ...(typed !== project.code && { code: typed }), ...(status !== project.status && { status }) };
  const refuseCode = (message: string) => { setCodeError(message); codeInput.current?.focus(); };

  const onSubmit = (ev: FormEvent) => {
    ev.preventDefault();
    if (saving.current) return;
    setError('');
    setCodeError('');
    if (!typed) return refuseCode('Project code is required.');
    if (input.code && !CODE.test(input.code)) return refuseCode(CODE_RULE);
    saving.current = true;
    update.mutate(
      { input, version: project.version },
      {
        onSuccess: () => navigate(paths.project(project.id)),
        onError: (err) => {
          const { message, fields } = parseApiError(err);
          if (errorCode(err) === 'DUPLICATE_CODE') return refuseCode('This project code is already used by a project or another offer.');
          if (errorCode(err) === 'VALIDATION_ERROR' && fields.code) return refuseCode(CODE_RULE);
          if (errorCode(err) !== 'VERSION_CONFLICT') return setError(message);
          void qc.invalidateQueries({ queryKey: projectKeys.detail(project.id) });
          setError('The project was changed in the meantime and has been loaded again. Check your changes, then save.');
        },
        onSettled: () => { saving.current = false; },
      },
    );
  };

  return (
    <div className="ps">
      <div className="pm-tab-head"><h2>{t('Settings')}</h2></div>
      <SettingsTabs project={project} className="pa-subtabs" />
      <p className="pp-lock ps-locked" role="note"><LockIcon /><span><strong>{t('Details are locked')}.</strong> {t('Changes to scope or dates go through a change request. You can still change the project code and the status.')}</span></p>
      {error && <div className="form-alert" role="alert">{t(error)}</div>}
      <form onSubmit={onSubmit} noValidate onReset={() => { setEdit({}); setError(''); setCodeError(''); }}>
        <div className="ps-grid">
          <section className="ps-card">
            <h3>{t('General information')}</h3>
            <label className="ps-f">{t('Project name')}<input value={project.name} disabled /></label>
            <div className="ps-f">
              <label htmlFor="ps-code">{t('Project code')}</label>
              <input ref={codeInput} id="ps-code" className="ps-code" value={edit.code ?? project.code} readOnly={update.isPending} maxLength={20} autoComplete="off" spellCheck={false}
                aria-invalid={!!codeError} aria-describedby="ps-code-hint" onChange={(e) => { setEdit({ ...edit, code: e.target.value }); setCodeError(''); }} />
              <small id="ps-code-hint" role={codeError ? 'alert' : undefined} className={codeError ? 'field-error' : undefined}>
                {codeError ? t(codeError) : <>{t(CODE_RULE)} {t('Existing tasks keep their numbers; new tasks start with the new code.')}</>}
              </small>
            </div>
            <div className="ps-two">
              <label className="ps-f">{t('Project type')}<input value={t(project.type === 'external' ? 'External project' : 'Internal project')} disabled /></label>
              <label className="ps-f">
                {t('Project status')}
                <select value={status} disabled={update.isPending} onChange={(e) => setEdit({ ...edit, status: e.target.value as ProjectStatus })}>
                  {PROJECT_STATUSES.map((s) => <option key={s} value={s}>{t(STATUS_LABEL[s])}</option>)}
                </select>
              </label>
            </div>
            <label className="ps-f">{t('Description')}<textarea value={project.description ?? ''} disabled /></label>
          </section>
          <div>
            <section className="ps-card">
              <h3>{t('Ownership')}</h3>
              <label className="ps-f">{t('Project Manager')}<input value={user.name} disabled /></label>
              <label className="ps-f">{t('Client organisation')}<input value={project.client_organisation?.name ?? '-'} disabled /></label>
            </section>
            <section className="ps-card ps-sched">
              <h3>{t('Delivery schedule')}</h3>
              <div className="ps-two">
                <label className="ps-f">{t('Start date')}<input type="date" value={project.start_date ?? ''} disabled /></label>
                <label className="ps-f">{t('Target finish')}<input type="date" value={project.target_end_date ?? ''} disabled /></label>
              </div>
            </section>
            <div className="ps-actions">
              <button type="reset" className="ps-btn">{t('Cancel')}</button>
              <button type="submit" className="ps-btn primary" disabled={update.isPending || !Object.keys(input).length}>{t(update.isPending ? 'Saving…' : 'Save changes')}</button>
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
      <div className="pm-tab-head">
        <h2>{t('Settings')}</h2>
        <button type="button" className="pa-btn" aria-expanded={adding} onClick={() => setAdding((a) => !a)}>{t('Add people')}</button>
      </div>
      <SettingsTabs project={project} className="pa-subtabs" />
      {adding && (
        <section className="card set-add" aria-label={t('Add people')}>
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
                {people.map((m) => row(m.user_id, m.name, 'Team member', 'Assigned project work', false, '#13795f'))}
              </tbody>
            </table>
          </div>
          <div className="pa-foot">{t(total === 1 ? '{n} person in this project' : '{n} people in this project', { n: total })}</div>
        </section>
      )}
      {project.type === 'external' && <ClientContactsPanel projectId={project.id} />}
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
      <div className="pm-tab-head"><h2>{t('Settings')}</h2></div>
      <SettingsTabs project={project} className="pa-subtabs" />
      <section className="ma-card" aria-label={t('Member access details')}>
        <div className="ma-head">
          <span className="ma-av" aria-hidden="true">{initialsOf(name)}</span>
          <div><strong>{name}</strong><small>{t('Project member')}</small></div>
        </div>
        <h3>{t('Access details')}</h3>
        <dl className="ma-facts">
          <div><dt>{t('Role')}</dt><dd>{lead ? t('Project Manager') : t('Team member')}</dd></div>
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

/** Client contacts listed for an external project, shown under People & access. */
function ClientContactsPanel({ projectId }: { projectId: string }) {
  const { t } = usePrefs();
  const contacts = useQuery({ queryKey: ['stakeholders', projectId], queryFn: () => api<Stakeholder[]>(`/projects/${projectId}/stakeholders`) });
  const list = contacts.data ?? [];
  if (contacts.isPending) return <LoadingState title={t('Loading contacts')} text={t('Fetching the client contacts.')} />;
  if (contacts.isError) return <ErrorState title={t('We couldn’t load the contacts')} text={t('Check your connection and try again.')} onRetry={() => void contacts.refetch()} />;
  return (
    <section className="ca-panel" aria-label={t('Client contacts')}>
      <header><span>{t('Client contacts')} ({list.length})</span><span>{t('CONTACT EMAIL')}</span></header>
      <ul>
        {list.map((c, i) => (
          <li key={c.id}>
            <div className="pa-who">
              <span className="ca-sq" style={{ background: SQUARE[i % SQUARE.length] }} aria-hidden="true">{initialsOf(c.name)}</span>
              <div><strong>{c.name}</strong><small>{c.role_title ?? t('Client contact')}</small></div>
            </div>
            <div>
              <small className="ca-k">{t('EMAIL')}</small>
              <div className="ca-v" style={c.email ? undefined : { color: '#5f6479' }}>{c.email || t('Not provided')}</div>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
