import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useProjectContext } from './ClientProjectLayout';
import { initialsOf } from './format';

/** Contacts tab: the people to write to, in the shared list card (as accountManager/StakeholdersPage). */
export function ClientContactsPage() {
  const { project } = useProjectContext();
  const { t } = usePrefs();

  return (
    <section className="pm-desk pm-list am-desk am-people" aria-labelledby="client-contacts-title">
      <div className="pm-tab-head"><h2 id="client-contacts-title">{t('Contacts')}</h2></div>
      <div className="workdesk-list">
        {project.contacts.length === 0 ? (
          <div className="workdesk-empty"><h3>{t('No contacts yet')}</h3></div>
        ) : (
          <div className="pm-list-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t('Name')}</th>
                  <th scope="col">{t('Email')}</th>
                  <th scope="col">{t('Phone')}</th>
                </tr>
              </thead>
              <tbody>
                {project.contacts.map((c) => (
                  <tr key={c.email || c.name}>
                    <th scope="row">
                      <span className="am-person"><i aria-hidden="true">{initialsOf(c.name)}</i><span>{c.name}<small>{t(c.role)}</small></span></span>
                    </th>
                    <td>{c.email ? <a href={`mailto:${c.email}`}>{c.email}</a> : '–'}</td>
                    <td>{c.phone ? <a href={`tel:${c.phone.replace(/[^+\d]/g, '')}`}>{c.phone}</a> : '–'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
