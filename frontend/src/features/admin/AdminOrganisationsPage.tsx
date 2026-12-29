import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Icon } from '@/features/client/icons';
import { useAdminUsers } from './adminApi';
import { useOrganisations, type CreatedMember } from './organisationsApi';
import { NewOrganisationModal } from './NewOrganisationModal';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/pmList.css';
import './adminList.css';
import { ListPager, ShareLinkModal, initials, usePaged } from './AdminUi';

export function AdminOrganisationsPage() {
  const { t } = usePrefs();
  const list = useOrganisations();
  const contacts = useAdminUsers('', 'client', 'all');
  const orgs = (list.data?.items ?? []).filter((o) => !o.archived_at);

  // Projects and contacts of an organisation come from its client contacts.
  const byOrg = useMemo(() => {
    const map = new Map<string, { projects: string[]; people: string[] }>();
    for (const u of contacts.data?.items ?? []) {
      if (!u.organisation || !u.is_active) continue;
      const entry = map.get(u.organisation.id) ?? { projects: [], people: [] };
      entry.people.push(u.name);
      for (const p of u.projects) if (!entry.projects.includes(p.name)) entry.projects.push(p.name);
      map.set(u.organisation.id, entry);
    }
    return map;
  }, [contacts.data]);

  const [creating, setCreating] = useState(false);
  const [invited, setInvited] = useState<CreatedMember | null>(null);
  const [q, setQ] = useState('');
  const [project, setProject] = useState('');
  const projects = [...new Set(orgs.flatMap((o) => byOrg.get(o.id)?.projects ?? []))].sort((a, b) => a.localeCompare(b));
  const needle = q.trim().toLowerCase();
  const found = orgs.filter((o) => {
    const info = byOrg.get(o.id);
    if (project && !info?.projects.includes(project)) return false;
    return !needle || [o.name, ...(info?.projects ?? []), ...(info?.people ?? [])].some((v) => v.toLowerCase().includes(needle));
  });
  const paged = usePaged(found);
  const { shown, setPage } = paged;
  const clearFilters = () => {
    setQ('');
    setProject('');
    setPage(1);
  };

  return (
    <main className="bf-content admin-list pm-list">
      <div className="bf-head">
        <h1>{t('Client organisations')}</h1>
        <button type="button" className="bf-btn primary" onClick={() => setCreating(true)}>{t('New client organisation')}</button>
      </div>
      <section className="workdesk-list" aria-label={t('Organisations')}>
        <div className="workdesk-controls">
          <div className="pm-list-tools">
            <label className="workdesk-search">
              <Icon name="search" />
              <input
                type="search"
                placeholder={t('Search organisation, project or contact')}
                aria-label={t('Search organisation, project or contact')}
                value={q}
                onChange={(e) => { setQ(e.target.value); setPage(1); }}
              />
            </label>
            <select value={project} aria-label={t('Project')} onChange={(e) => { setProject(e.target.value); setPage(1); }}>
              <option value="">{t('All projects')}</option>
              {projects.map((name) => <option key={name} value={name}>{name}</option>)}
            </select>
          </div>
        </div>
        {list.isError && (
          <p className="bf-error" role="alert">
            {describeApiError(list.error, t('We couldn’t load organisations'))}{' '}
            <button type="button" className="bf-link" onClick={() => list.refetch()}>{t('Retry')}</button>
          </p>
        )}
        {list.isPending && <div className="workdesk-empty" role="status">{t('Loading organisations')}</div>}
        {list.data && !orgs.length && <div className="workdesk-empty"><h3>{t('No organisations yet.')}</h3></div>}
        {orgs.length > 0 && !found.length && (
          <div className="workdesk-empty">
            <h3>{t('No organisations match your search.')}</h3>
            <button type="button" onClick={clearFilters}>{t('Clear filters')}</button>
          </div>
        )}
        {found.length > 0 && (
          <div className="pm-list-scroll">
            <table aria-busy={list.isFetching}>
              <thead>
                <tr>
                  <th scope="col">{t('Organisation')}</th>
                  <th scope="col">{t('Project')}</th>
                  <th scope="col">{t('Client contacts')}</th>
                  <td />
                </tr>
              </thead>
              <tbody>
                {shown.map((o) => {
                  const info = byOrg.get(o.id);
                  return (
                    <tr key={o.id}>
                      <th scope="row">
                        <div className="bf-person">
                          <span className="bf-av" aria-hidden="true">{initials(o.name)}</span>
                          <Link to={paths.adminOrganisation(o.id)}>{o.name}</Link>
                        </div>
                      </th>
                      <td className="names">{info?.projects.join(', ') || '–'}</td>
                      <td className="names">{info?.people.join(', ') || '–'}</td>
                      <td className="go"><Icon name="arrow" /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <ListPager paged={paged} label="Showing {from}–{to} of {total} organisations" />
      </section>
      {creating && <NewOrganisationModal onClose={() => setCreating(false)} onCreated={(member) => { setCreating(false); setInvited(member); }} />}
      {invited && (
        <ShareLinkModal
          name={invited.member.name}
          email={invited.member.email}
          url={invited.invite.url}
          expiresAt={invited.invite.expires_at}
          emailed={invited.invite.emailed}
          onClose={() => setInvited(null)}
        />
      )}
    </main>
  );
}
