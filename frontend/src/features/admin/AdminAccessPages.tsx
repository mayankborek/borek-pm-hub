import { Fragment, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { Icon } from '@/features/client/icons';
import { ROLE_LABEL, useAdminUsers } from './adminApi';
import {
  downloadAccessExport,
  useAccessOverview,
  usePersonProjectAccess,
  usePersonProjects,
  useResetRole,
  useResetSection,
  useRoleMatrix,
  useSetProjectControl,
  useSetRolePermission,
  type PersonProject,
  type RoleCell,
  type RoleColumn,
  type Section,
} from './accessApi';
import { Back, ConfirmModal, ListPager, Tabs, initials, usePaged, usePopover } from './AdminUi';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/pmList.css';
import './adminList.css';
import './adminAccess.css';

/** Project names shown per person before "+2". */
const MAX_CHIPS = 3;
/** The export names people one by one in its URL up to this many; beyond it, the server applies the filters itself. */
const MAX_EXPORT_IDS = 100;
/** A person's project list gets a search field above this many projects. */
const SEARCH_FROM = 8;
/** The section that starts open (backend key). */
const FIRST_SECTION = 'project_overview';
/** Administrators are left out: they manage the workspace and work on no project. */
const ROLE_FILTERS = ['developer', 'pm', 'account_manager', 'manager', 'client'];
const ACCESS_LABEL: Record<string, string> = { project_lead: 'Project Lead', developer: 'Project member', account_manager: 'Account Manager', manager: 'Manager' };
const roleName = (key: string) => ROLE_LABEL[key] ?? key;

export function AdminAccessPage({ tab }: { tab: 'people' | 'roles' }) {
  const { t } = usePrefs();
  return (
    <main className="bf-content admin-list admin-access pm-list">
      <div className="bf-head"><h1>{t('Access')}</h1></div>
      <Tabs
        items={[
          { to: paths.adminAccess, label: 'Person access', on: tab === 'people' },
          { to: paths.adminRoles, label: 'Role permissions', on: tab === 'roles' },
        ]}
      />
      {tab === 'people' ? <PersonAccess /> : <RolePermissions />}
    </main>
  );
}

// ---- Person access ------------------------------------------------------------------------------------

function PersonAccess() {
  const { t } = usePrefs();
  const toast = useToast();
  const list = useAdminUsers('', '', 'active');
  const overview = useAccessOverview();
  const [q, setQ] = useState('');
  const [role, setRole] = useState('');
  const [projectId, setProjectId] = useState('');
  const [picked, setPicked] = useState<string[]>([]);
  const [exporting, setExporting] = useState(false);
  const exportMenu = usePopover();

  const people = useMemo(() => {
    const reach = new Map((overview.data ?? []).map((p) => [p.id, p.projects]));
    return (list.data?.items ?? [])
      .filter((u) => u.role !== 'admin')
      .map((u) => {
        // One project can be listed twice: as a member and as the client's Account Manager.
        const projects = new Map((reach.get(u.id) ?? []).map((p) => [p.project_id, p.project_name]));
        return { ...u, reach: [...projects].map(([id, name]) => ({ id, name })) };
      });
  }, [list.data, overview.data]);
  const projects = useMemo(() => {
    const all = new Map(people.flatMap((u) => u.reach.map((p) => [p.id, p.name] as const)));
    return [...all].sort((a, b) => a[1].localeCompare(b[1]));
  }, [people]);

  const needle = q.trim().toLowerCase();
  const rows = people.filter(
    (u) =>
      (!role || u.role === role) &&
      // Managers reach every project without being a member of it.
      (!projectId || u.role === 'manager' || u.reach.some((p) => p.id === projectId)) &&
      (!needle || u.name.toLowerCase().includes(needle) || u.email.toLowerCase().includes(needle)),
  );
  const paged = usePaged(rows);
  const { shown, setPage } = paged;
  const filtered = !!(needle || role || projectId);
  const allPicked = rows.length > 0 && rows.every((u) => picked.includes(u.id));
  const failed = list.isError ? list : overview.isError ? overview : null;
  const loading = !failed && (list.isPending || overview.isPending);

  /** A filter change starts at page 1 with nothing ticked, so no hidden person ends up in the export. */
  const refilter = () => {
    setPage(1);
    setPicked([]);
  };
  const clearFilters = () => {
    setQ('');
    setRole('');
    setProjectId('');
    refilter();
  };
  const pick = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  /** The ticked people, or everyone in the filtered list. */
  const exportFile = async (format: 'pdf' | 'csv') => {
    exportMenu.setOpen(false);
    setExporting(true);
    const ids = picked.length ? picked : filtered ? rows.map((u) => u.id) : [];
    try {
      await downloadAccessExport(ids.length > MAX_EXPORT_IDS ? { q, role, projectId, personIds: [] } : { q: '', role: '', projectId: '', personIds: ids }, format);
    } catch (e) {
      toast.error(describeApiError(e, t('The export didn’t work. Try again.')));
    } finally {
      setExporting(false);
    }
  };

  return (
    <section className="workdesk-list" aria-label={t('Person access')}>
      <div className="workdesk-controls">
        {picked.length > 0 && (
          <p className="access-picked" role="status">
            {t('{n} selected', { n: picked.length })} <button type="button" className="bf-link" onClick={() => setPicked([])}>{t('Clear selection')}</button>
          </p>
        )}
        <div className="pm-list-tools">
          <label className="workdesk-search">
            <Icon name="search" />
            <input type="search" placeholder={t('Search name or email')} aria-label={t('Search name or email')} value={q} onChange={(e) => { setQ(e.target.value); refilter(); }} />
          </label>
          <select value={projectId} aria-label={t('Project')} onChange={(e) => { setProjectId(e.target.value); refilter(); }}>
            <option value="">{t('All projects')}</option>
            {projects.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
          <select value={role} aria-label={t('Role')} onChange={(e) => { setRole(e.target.value); refilter(); }}>
            <option value="">{t('All roles')}</option>
            {ROLE_FILTERS.map((r) => <option key={r} value={r}>{t(roleName(r))}</option>)}
          </select>
          <div className="bf-anchor" ref={exportMenu.ref}>
            <button type="button" className="bf-btn access-export" disabled={exporting || !rows.length} aria-haspopup="menu" aria-expanded={exportMenu.open} onClick={() => exportMenu.setOpen((o) => !o)}>
              <Icon name="download" />{picked.length ? t('Export {n} selected', { n: picked.length }) : t('Export')}
            </button>
            {exportMenu.open && (
              <div className="bf-menu" role="menu" style={{ right: 0, top: 40 }}>
                <button type="button" className="item" role="menuitem" onClick={() => void exportFile('pdf')}>{t('Export as PDF')}</button>
                <button type="button" className="item" role="menuitem" onClick={() => void exportFile('csv')}>{t('Export as CSV')}</button>
              </div>
            )}
          </div>
        </div>
      </div>

      {failed && (
        <p className="bf-error" role="alert">
          {describeApiError(failed.error, t('We couldn’t load users'))}{' '}
          <button type="button" className="bf-link" onClick={() => void failed.refetch()}>{t('Retry')}</button>
        </p>
      )}
      {loading && <div className="workdesk-empty" role="status">{t('Loading users')}</div>}
      {!loading && !failed && !rows.length && (
        <div className="workdesk-empty">
          <h3>{t('No people match your search.')}</h3>
          {filtered && <button type="button" onClick={clearFilters}>{t('Clear filters')}</button>}
        </div>
      )}
      {!loading && !failed && rows.length > 0 && (
        <>
          <div className="pm-list-scroll">
            <table>
              <thead>
                <tr>
                  <td className="tick"><input type="checkbox" checked={allPicked} aria-label={t('Select everyone in this list')} onChange={() => setPicked(allPicked ? [] : rows.map((u) => u.id))} /></td>
                  <th scope="col">{t('Person')}</th>
                  <th scope="col">{t('Role')}</th>
                  <th scope="col">{t('Projects they can access')}</th>
                  <td />
                </tr>
              </thead>
              <tbody>
                {shown.map((u) => (
                  <tr key={u.id}>
                    <td className="tick"><input type="checkbox" checked={picked.includes(u.id)} aria-label={t('Select {name}', { name: u.name })} onChange={() => pick(u.id)} /></td>
                    <th scope="row">
                      <div className="bf-person">
                        <span className="bf-av" aria-hidden="true">{initials(u.name)}</span>
                        <div>{u.role === 'client' ? u.name : <Link to={paths.adminAccessPerson(u.id)}>{u.name}</Link>}<small>{u.email}</small></div>
                      </div>
                    </th>
                    <td>{t(roleName(u.role))}</td>
                    <td><ProjectChips all={u.role === 'manager'} projects={u.reach} current={projectId} /></td>
                    {/* A client contact has no switches here: their access is set on their organisation. */}
                    {u.role === 'client' ? (
                      <td className="go">{u.organisation && <Link className="access-org" to={paths.adminOrganisation(u.organisation.id)}>{t('Open organisation')}</Link>}</td>
                    ) : (
                      <td className="go"><Icon name="arrow" /></td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ListPager paged={paged} label="Showing {from}–{to} of {total} people" />
        </>
      )}
    </section>
  );
}

/** The first few project names, then "+2". The project being filtered on always shows, first and highlighted. */
function ProjectChips({ all, projects, current }: { all: boolean; projects: { id: string; name: string }[]; current: string }) {
  const { t } = usePrefs();
  if (all) return <span className="access-chip is-all">{t('All projects')}</span>;
  if (!projects.length) return <span>{t('No projects')}</span>;
  const sorted = [...projects].sort((a, b) => Number(b.id === current) - Number(a.id === current));
  const rest = sorted.slice(MAX_CHIPS);
  return (
    <div className="access-chips">
      {sorted.slice(0, MAX_CHIPS).map((p) => <span key={p.id} className={p.id === current ? 'access-chip is-on' : 'access-chip'} title={p.name}>{p.name}</span>)}
      {rest.length > 0 && <span className="access-more" title={rest.map((p) => p.name).join(', ')}>+{rest.length}<span className="sr-only"> {rest.map((p) => p.name).join(', ')}</span></span>}
    </div>
  );
}

// ---- Role permissions -----------------------------------------------------------------------------------

/** The matrix rows, grouped by section in the order the server lists them. */
function groupRows(roles: RoleColumn[]) {
  const groups: { section: string; cells: RoleCell[] }[] = [];
  for (const cell of roles[0]?.permissions ?? []) {
    const last = groups[groups.length - 1];
    if (last?.section === cell.section) last.cells.push(cell);
    else groups.push({ section: cell.section, cells: [cell] });
  }
  return groups;
}

function RolePermissions() {
  const { t } = usePrefs();
  const toast = useToast();
  const matrix = useRoleMatrix();
  const setPermission = useSetRolePermission();
  const reset = useResetRole();
  const [resetting, setResetting] = useState<RoleColumn | null>(null);
  const roles = matrix.data?.roles ?? [];
  const nameOf = (r: RoleColumn) => t(ROLE_LABEL[r.role] ?? r.label);
  const fail = (e: unknown) => toast.error(describeApiError(e, t('That didn’t work. Try again.')));

  return (
    <section className="workdesk-list" aria-label={t('Role permissions')}>
      {matrix.isError && (
        <p className="bf-error" role="alert">
          {describeApiError(matrix.error, t('We couldn’t load role permissions'))}{' '}
          <button type="button" className="bf-link" onClick={() => void matrix.refetch()}>{t('Retry')}</button>
        </p>
      )}
      {matrix.isPending && <div className="workdesk-empty" role="status">{t('Loading…')}</div>}
      {roles.length > 0 && (
        <>
          <div className="pm-list-scroll">
            <table className="access-matrix">
              <thead>
                <tr>
                  <th scope="col">{t('Permission')}</th>
                  {roles.map((r) => (
                    <th key={r.role} scope="col">
                      {nameOf(r)}
                      {r.editable ? (
                        <button type="button" className="bf-link" disabled={!r.customised || reset.isPending} aria-label={`${t('Reset to default')}: ${nameOf(r)}`} onClick={() => setResetting(r)}>
                          {t(r.customised ? 'Reset to default' : 'Default')}
                        </button>
                      ) : (
                        <small title={t('This role has fixed permissions.')}>{t('Fixed')}</small>
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {groupRows(roles).map((g) => (
                  <Fragment key={g.section}>
                    <tr className="group"><th scope="colgroup" colSpan={roles.length + 1}>{t(g.section)}</th></tr>
                    {g.cells.map((row) => (
                      <tr key={row.key}>
                        <th scope="row">{t(row.label)}</th>
                        {roles.map((r) => {
                          const cell = r.permissions.find((x) => x.key === row.key);
                          return (
                            <td key={r.role}>
                              <PermissionCell
                                cell={cell}
                                role={nameOf(r)}
                                busy={setPermission.isPending || reset.isPending}
                                onChange={(enabled) =>
                                  setPermission.mutate(
                                    { role: r.role, permission: row.key, enabled },
                                    { onSuccess: () => toast.success(t(enabled ? '{role}: “{permission}” is on.' : '{role}: “{permission}” is off.', { role: nameOf(r), permission: t(row.label) })), onError: fail },
                                  )
                                }
                              />
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="workdesk-list-footer access-legend">
            <li><b>{t('Always')}</b> {t('can’t be switched off')}</li>
            <li><b>–</b> {t('doesn’t apply to this role')}</li>
            <li><i className="access-dot" aria-hidden="true" /> {t('changed from the default')}</li>
          </ul>
        </>
      )}
      {resetting && (
        <ConfirmModal
          title="Reset to default?"
          text={t('All changes made to the {role} role are undone. This applies to everyone with that role.', { role: nameOf(resetting) })}
          confirm="Reset to default"
          busy={reset.isPending}
          onConfirm={() => reset.mutate(resetting.role, { onSuccess: () => toast.success(t('{role} is back to the default permissions.', { role: nameOf(resetting) })), onError: fail, onSettled: () => setResetting(null) })}
          onCancel={() => setResetting(null)}
        />
      )}
    </section>
  );
}

function PermissionCell({ cell, role, busy, onChange }: { cell?: RoleCell; role: string; busy: boolean; onChange: (enabled: boolean) => void }) {
  const { t } = usePrefs();
  if (!cell || cell.value === 'none') return <span aria-label={t('doesn’t apply to this role')}>–</span>;
  if (cell.value === 'always') return <>{t('Always')}</>;
  const changed = cell.value !== cell.default;
  return (
    <span className="access-switch">
      <input
        type="checkbox"
        role="switch"
        className="bf-sw"
        checked={cell.value === 'on'}
        disabled={!cell.editable || busy}
        aria-label={`${t(cell.label)}: ${role}${changed ? ` (${t('changed from the default')})` : ''}`}
        onChange={(e) => onChange(e.target.checked)}
      />
      {changed && <i className="access-dot" title={t('changed from the default')} />}
    </span>
  );
}

// ---- One person ------------------------------------------------------------------------------------------

/** Projects on the left, the chosen project's switches on the right. Without a project in the URL the first one opens. */
export function AdminPersonAccessPage() {
  const { t } = usePrefs();
  const navigate = useNavigate();
  const { userId = '', projectId = '' } = useParams();
  const list = useAdminUsers('', '', 'all');
  const projects = usePersonProjects(userId);
  const [q, setQ] = useState('');
  const user = (list.data?.items ?? []).find((u) => u.id === userId);
  const items = projects.data?.items ?? [];
  const project = items.find((p) => p.id === projectId) ?? items[0];
  const needle = q.trim().toLowerCase();
  const found = items.filter((p) => !needle || p.name.toLowerCase().includes(needle) || p.code.toLowerCase().includes(needle));
  const customised = items.filter((p) => p.customised).length;

  if (!user) {
    return (
      <main className="bf-content admin-list admin-access">
        <Back to={paths.adminAccess} label="Person access" />
        <h2>{t(list.isPending ? 'Loading users' : 'User not found')}</h2>
      </main>
    );
  }

  return (
    <main className="bf-content admin-list admin-access">
      <Back to={paths.adminAccess} label="Person access" />
      <header className="workdesk-list access-who">
        <span className="bf-av" aria-hidden="true">{initials(user.name)}</span>
        <div className="access-who-name">
          <h1>{user.name}</h1>
          <p>{user.email}</p>
        </div>
        <dl>
          <div><dt>{t('Role')}</dt><dd>{t(roleName(user.role))}</dd></div>
          <div><dt>{t('Projects')}</dt><dd>{projects.data ? items.length : '–'}</dd></div>
          <div><dt>{t('Customised')}</dt><dd>{projects.data ? customised : '–'}</dd></div>
        </dl>
        <Link className="bf-btn" to={paths.adminUser(user.id)}>{t('View profile')}</Link>
      </header>

      {projects.isError && (
        <p className="bf-error" role="alert">
          {describeApiError(projects.error, t('We couldn’t load this person’s projects'))}{' '}
          <button type="button" className="bf-link" onClick={() => void projects.refetch()}>{t('Retry')}</button>
        </p>
      )}
      {projects.isPending && <p className="access-intro" role="status">{t('Loading…')}</p>}
      {projects.data && !project && (
        <section className="workdesk-list workdesk-empty">
          <h3>{t(projects.data.editable ? 'This person is not on any project yet.' : 'This person’s permissions can’t be changed.')}</h3>
        </section>
      )}
      {project && (
        <div className="access-split">
          <nav className="workdesk-list access-projects" aria-label={t('Projects')}>
            <h2>{t('Projects')}</h2>
            {items.length > SEARCH_FROM && (
              <label className="workdesk-search">
                <Icon name="search" />
                <input type="search" placeholder={t('Search projects')} aria-label={t('Search projects')} value={q} onChange={(e) => setQ(e.target.value)} />
              </label>
            )}
            <ul>
              {found.map((p) => (
                <li key={p.id}>
                  <Link to={paths.adminAccessProject(user.id, p.id)} replace className={p.id === project.id ? 'on' : undefined} aria-current={p.id === project.id ? 'true' : undefined}>
                    <b>{p.name}</b>
                    <small>{t(ACCESS_LABEL[p.access] ?? p.access)}{p.customised && <em>{t('Customised')}</em>}</small>
                  </Link>
                </li>
              ))}
            </ul>
            {!found.length && <p className="access-none">{t('No projects match your search.')}</p>}
          </nav>
          {/* Narrow screens: the list becomes a dropdown (adminAccess.css). */}
          <label className="pm-list-tools access-project">
            {t('Project')}
            <select value={project.id} onChange={(e) => navigate(paths.adminAccessProject(user.id, e.target.value), { replace: true })}>
              {items.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <ProjectPermissions userId={user.id} project={project} editable={projects.data?.editable ?? false} />
        </div>
      )}
    </main>
  );
}

/** One project's sections, folded with an "on" count each. A switch is saved as soon as it is flipped. */
function ProjectPermissions({ userId, project, editable }: { userId: string; project: PersonProject; editable: boolean }) {
  const { t } = usePrefs();
  const access = usePersonProjectAccess(userId, project.id);
  // Kept when another project is chosen, so the same section can be compared across projects.
  const [open, setOpen] = useState<string[]>([FIRST_SECTION]);
  // Another project's switches (kept while loading) must never be shown as this one's.
  const sections = access.data?.project.id === project.id ? access.data.sections : null;
  const labels = new Map((sections ?? []).flatMap((s) => s.controls.map((x) => [x.key, x.label] as const)));
  const allOpen = !!sections?.every((s) => open.includes(s.key));

  return (
    <section className="workdesk-list access-permissions" aria-labelledby="access-project-name">
      <header>
        <div>
          <h2 id="access-project-name">{project.name}</h2>
          <p>{t(editable ? 'Changes are saved at once and apply to this project only.' : 'This person’s permissions can’t be changed.')}</p>
        </div>
        {sections && <button type="button" className="bf-link" onClick={() => setOpen(allOpen ? [] : sections.map((s) => s.key))}>{t(allOpen ? 'Collapse all' : 'Expand all')}</button>}
      </header>
      {access.isError ? (
        <p className="bf-error" role="alert">
          {describeApiError(access.error, t('We couldn’t load this person’s access'))}{' '}
          <button type="button" className="bf-link" onClick={() => void access.refetch()}>{t('Retry')}</button>
        </p>
      ) : !sections ? (
        <p className="access-none" role="status">{t('Loading…')}</p>
      ) : (
        sections.map((s) => (
          <SectionPanel
            key={`${project.id}:${s.key}`}
            userId={userId}
            projectId={project.id}
            section={s}
            labels={labels}
            editable={editable}
            open={open.includes(s.key)}
            onToggle={() => setOpen((o) => (o.includes(s.key) ? o.filter((k) => k !== s.key) : [...o, s.key]))}
          />
        ))
      )}
    </section>
  );
}

function SectionPanel({ userId, projectId, section, labels, editable, open, onToggle }: { userId: string; projectId: string; section: Section; labels: Map<string, string>; editable: boolean; open: boolean; onToggle: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const setControl = useSetProjectControl(userId, projectId);
  const reset = useResetSection(userId, projectId);
  const busy = setControl.isPending || reset.isPending;
  const fail = (e: unknown) => toast.error(describeApiError(e, t('That didn’t work. Try again.')));
  const id = `access-${section.key}`;
  return (
    <div className="access-section">
      <div className="access-section-head">
        <h3>
          <button type="button" aria-expanded={open} aria-controls={id} onClick={onToggle}>
            <Icon name="chevron" />
            {t(section.label)}
            {section.customised && <span className="workdesk-status is-in_progress">{t('Customised')}</span>}
            <span className="access-count">{t('{n} of {total} on', { n: section.controls.filter((x) => x.enabled).length, total: section.controls.length })}</span>
          </button>
        </h3>
        {editable && section.customised && (
          <button type="button" className="bf-link" disabled={busy} aria-label={`${t('Reset to default')}: ${t(section.label)}`} onClick={() => reset.mutate(section.key, { onSuccess: () => toast.success(t('Section reset to default.')), onError: fail })}>{t('Reset to default')}</button>
        )}
      </div>
      <div id={id} className="access-controls" hidden={!open}>
        {section.controls.map((c) => (
          <label key={c.key}>
            <span>
              {t(c.label)}{c.customised && <i className="access-dot" title={t('changed from the default')} />}
              {!c.editable && <small>{t('Can’t be changed here')}</small>}
              {c.linked_with.length > 0 && <small>{t('Also changes: {list}', { list: c.linked_with.map((k) => t(labels.get(k) ?? k)).join(', ') })}</small>}
            </span>
            <input
              type="checkbox"
              role="switch"
              className="bf-sw"
              checked={c.enabled}
              disabled={!editable || !c.editable || busy}
              data-fixed={!editable || !c.editable || undefined}
              onChange={(e) => setControl.mutate({ permission: c.key, enabled: e.target.checked }, { onError: fail })}
            />
          </label>
        ))}
      </div>
    </div>
  );
}
