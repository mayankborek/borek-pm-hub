import { useState } from 'react';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { initialsOf } from '@/features/client/format';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { RemoveStakeholderDialog, StakeholderDialog } from '@/features/client/StakeholderDialog';
import type { ClientContact } from '@/features/client/types';

/**
 * Stakeholders tab of Account Managers and Managers: the project's contacts, in the shared list card. Both add, edit and remove
 * stakeholders of the register; internal projects are read only for Account Managers (Mayank, 11.12.2026).
 */
export function StakeholdersPage() {
  const { project } = useProjectContext();
  const canEdit = useAuth().user?.role === 'manager' || !project.internal;
  const { t } = usePrefs();
  // `null` = closed, `{}` = adding, a contact = editing it.
  const [dialog, setDialog] = useState<{ person?: ClientContact } | null>(null);
  const [removing, setRemoving] = useState<ClientContact | null>(null);

  return (
    <section className="pm-list" aria-labelledby="am-stakeholders-title">
      <div className="pm-tab-head">
        <h2 id="am-stakeholders-title">{t('Stakeholders')}</h2>
        {canEdit && <button type="button" className="btn primary" onClick={() => setDialog({})}>{t('Add stakeholder')}</button>}
      </div>
      <div className="workdesk-list">
        {!project.contacts.length ? (
          <div className="workdesk-empty"><h3>{t('No stakeholders yet')}</h3></div>
        ) : (
          <div className="pm-list-scroll">
            <table className="am-people">
              <thead>
                <tr>
                  <th scope="col">{t('Name')}</th>
                  <th scope="col">{t('Role')}</th>
                  <th scope="col">{t('Email')}</th>
                  <th scope="col">{t('Phone')}</th>
                  <td />
                </tr>
              </thead>
              <tbody>
                {project.contacts.map((c) => (
                  <tr key={c.stakeholderId ?? c.email + c.name}>
                    <th scope="row"><span className="am-person"><i aria-hidden="true">{initialsOf(c.name)}</i>{c.name}</span></th>
                    <td>{c.role ? t(c.role) : '–'}</td>
                    <td>{c.email ? <a className="pm-desk-link" href={`mailto:${c.email}`}>{c.email}</a> : '–'}</td>
                    <td>{c.phone ? <a href={`tel:${c.phone.replace(/[^+\d]/g, '')}`}>{c.phone}</a> : '–'}</td>
                    <td className="acts">
                      {canEdit && c.stakeholderId && (
                        <>
                          <button type="button" aria-label={`${t('Edit')}: ${c.name}`} onClick={() => setDialog({ person: c })}>{t('Edit')}</button>
                          <button type="button" aria-label={`${t('Remove')}: ${c.name}`} onClick={() => setRemoving(c)}>{t('Remove')}</button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {dialog && <StakeholderDialog projectId={project.id} person={dialog.person} onClose={() => setDialog(null)} />}
      {removing && <RemoveStakeholderDialog projectId={project.id} person={removing} onClose={() => setRemoving(null)} />}
    </section>
  );
}
