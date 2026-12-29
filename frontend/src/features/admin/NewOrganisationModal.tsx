import { useState } from 'react';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { useAdminUsers } from './adminApi';
import { useCreateOrganisation, type CreatedMember } from './organisationsApi';
import { EMAIL_RE, Field, Modal } from './AdminUi';

/** The few things needed to start. Industry, website, more contacts and the rest are on the organisation's own page. */
export function NewOrganisationModal({ onClose, onCreated }: { onClose: () => void; onCreated: (invited: CreatedMember | null) => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const create = useCreateOrganisation();
  const managers = useAdminUsers('', 'account_manager', 'active').data?.items ?? [];
  const pms = useAdminUsers('', 'pm', 'active').data?.items ?? [];
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [invite, setInvite] = useState(false);
  const [contactName, setContactName] = useState('');
  const [managerId, setManagerId] = useState('');
  const [pmId, setPmId] = useState('');
  const [tried, setTried] = useState(false);
  const [error, setError] = useState('');

  const errors = {
    name: name.trim() ? '' : 'Enter an organisation name.',
    email: EMAIL_RE.test(email.trim()) ? '' : 'Enter a valid email address.',
    contactName: !invite || contactName.trim() ? '' : 'Enter a name.',
  };

  const save = async () => {
    setTried(true);
    setError('');
    if (create.isPending || errors.name || errors.email || errors.contactName) return;
    try {
      const org = await create.mutateAsync({
        name: name.trim(),
        managerId,
        details: { industry: '', website: '', primaryContactEmail: email, projectManagerId: pmId },
        contacts: invite ? [{ name: contactName.trim(), email: email.trim() }] : [],
      });
      toast.success('Organisation added.');
      onCreated(org.contacts_created[0] ?? null);
    } catch (e) {
      setError(describeApiError(e, t('That didn’t work. Try again.')));
    }
  };

  return (
    <Modal title="New client organisation" width={480} onClose={() => { if (!create.isPending) onClose(); }} onSubmit={() => void save()}>
      <Field label="Organisation name" error={tried ? errors.name : ''}>
        <input className="bf-input" type="text" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} autoComplete="off" />
      </Field>
      <Field label="Contact email" error={tried ? errors.email : ''}>
        <input className="bf-input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={320} autoComplete="off" />
      </Field>
      <label className="bf-check">
        <input type="checkbox" checked={invite} onChange={(e) => setInvite(e.target.checked)} />
        {t('Invite this contact to sign in')}
      </label>
      {invite && (
        <Field label="Contact name" error={tried ? errors.contactName : ''}>
          <input className="bf-input" type="text" value={contactName} onChange={(e) => setContactName(e.target.value)} maxLength={200} autoComplete="off" />
        </Field>
      )}
      <div className="two">
        <Field label="Account Manager (optional)">
          <select value={managerId} onChange={(e) => setManagerId(e.target.value)}>
            <option value="">{t('Not assigned')}</option>
            {managers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
        </Field>
        <Field label="Project Manager (optional)">
          <select value={pmId} onChange={(e) => setPmId(e.target.value)}>
            <option value="">{t('Not assigned')}</option>
            {pms.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
        </Field>
      </div>
      {error && <p className="bf-error" role="alert">{error}</p>}
      <div className="foot">
        <button type="button" className="bf-btn" disabled={create.isPending} onClick={onClose}>{t('Cancel')}</button>
        <button type="submit" className="bf-btn primary" disabled={create.isPending}>{t('Create organisation')}</button>
      </div>
    </Modal>
  );
}
