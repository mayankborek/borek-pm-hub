import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Icon } from '@/features/client/icons';
import { useAdminUsers } from './adminApi';
import { useOrganisations } from './organisationsApi';
import { UsersTabs } from './AdminUsersPage';
import { initials } from './AdminUi';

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

  return (
    <main className="bf-content admin-list pm-list">
      <div className="bf-head">
        <h1>{t('Client organisations')}</h1>
        <Link className="bf-btn primary" to={paths.adminOrganisationNew}>{t('New client organisation')}</Link>
      </div>
      <UsersTabs active="organisations" />
      <section className="workdesk-list" aria-label={t('Organisations')}>
        {list.isError && (
          <p className="bf-error" role="alert">
            {describeApiError(list.error, t('We couldn’t load organisations'))}{' '}
            <button type="button" className="bf-link" onClick={() => list.refetch()}>{t('Retry')}</button>
          </p>
        )}
        {list.isPending && <div className="workdesk-empty" role="status">{t('Loading organisations')}</div>}
        {list.data && !orgs.length && <div className="workdesk-empty"><h3>{t('No organisations yet.')}</h3></div>}
        {orgs.length > 0 && (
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
                {orgs.map((o) => {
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
      </section>
    </main>
  );
}
