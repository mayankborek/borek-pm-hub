import { useState, type FormEvent } from 'react';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { useCreatePreProject, usePreProjectOptions, type PreProjectNew } from './preProjectsApi';
import './preProjects.css';

const EMPTY = {
  client_name: '',
  contact_name: '',
  contact_position: '',
  account_manager_id: '',
  project_manager_id: '',
  problem_statement: '',
  project_type: '',
  size_tier: '',
  status: '',
  decision_date: '',
  second_meeting_date: '',
};

/** The Manager adds a Pre-Project. Picklists and people come from the same options as the edit form; the server validates and decides. */
export function CreatePreProjectDialog({ onClose }: { onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const options = usePreProjectOptions().data;
  const create = useCreatePreProject();
  const [f, setF] = useState(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const set = (patch: Partial<typeof f>) => setF({ ...f, ...patch });
  const orNull = (v: string) => (v === '' ? null : v);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (create.isPending) return;
    if (!f.client_name.trim()) {
      setError(t('Enter the client.'));
      return;
    }
    setError(null);
    const body: PreProjectNew = {
      client_name: f.client_name.trim(),
      contact_name: orNull(f.contact_name.trim()),
      contact_position: orNull(f.contact_position.trim()),
      account_manager_id: orNull(f.account_manager_id),
      project_manager_id: orNull(f.project_manager_id),
      problem_statement: orNull(f.problem_statement.trim()),
      project_type: orNull(f.project_type),
      size_tier: orNull(f.size_tier),
      decision_date: orNull(f.decision_date),
      second_meeting_date: orNull(f.second_meeting_date),
    };
    if (f.status) body.status = f.status;
    create.mutate(body, {
      onSuccess: () => {
        toast.success(t('Pre-Project created'));
        onClose();
      },
      onError: (err) => setError(describeApiError(err, t('The Pre-Project could not be created.'))),
    });
  };

  return (
    <div className="pp-modal-bg" role="presentation">
      <form className="pp-modal pp-form" role="dialog" aria-modal="true" aria-label={t('Create Pre-Project')} onSubmit={submit} noValidate>
        <h2>{t('Create Pre-Project')}</h2>
        <div className="pp-grid">
          <label>{t('Client')} *<input className="input" required autoFocus value={f.client_name} maxLength={200} onChange={(e) => set({ client_name: e.target.value })} /></label>
          <label>{t('Contact person')}<input className="input" value={f.contact_name} maxLength={200} onChange={(e) => set({ contact_name: e.target.value })} /></label>
          <label>{t('Position')}<input className="input" value={f.contact_position} maxLength={200} onChange={(e) => set({ contact_position: e.target.value })} /></label>
          <label>{t('Account Manager')}
            <select className="input" value={f.account_manager_id} onChange={(e) => set({ account_manager_id: e.target.value })}>
              <option value="">{t('Not assigned')}</option>
              {(options?.account_managers ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <label>{t('Project Manager')}
            <select className="input" value={f.project_manager_id} onChange={(e) => set({ project_manager_id: e.target.value })}>
              <option value="">{t('Not assigned')}</option>
              {(options?.project_managers ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <label>{t('Status')}
            <select className="input" value={f.status} onChange={(e) => set({ status: e.target.value })}>
              <option value="">{options?.statuses[0] ?? '-'}</option>
              {(options?.statuses ?? []).slice(1).map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
          <label>{t('Project type')}
            <select className="input" value={f.project_type} onChange={(e) => set({ project_type: e.target.value })}>
              <option value="">-</option>
              {(options?.project_types ?? []).map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
          <label>{t('Size tier')}
            <select className="input" value={f.size_tier} onChange={(e) => set({ size_tier: e.target.value })}>
              <option value="">-</option>
              {(options?.size_tiers ?? []).map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
          <label>{t('Client’s target decision date')}<input className="input" type="date" value={f.decision_date} onChange={(e) => set({ decision_date: e.target.value })} /></label>
          <label>{t('Date of the 2nd meeting')}<input className="input" type="date" value={f.second_meeting_date} onChange={(e) => set({ second_meeting_date: e.target.value })} /></label>
        </div>
        <label>{t('Problem statement')}<textarea className="input" rows={4} value={f.problem_statement} maxLength={10000} onChange={(e) => set({ problem_statement: e.target.value })} /></label>
        {error && <p className="pp-error" role="alert">{error}</p>}
        <div className="pp-actions">
          <button type="button" className="btn secondary" onClick={onClose} disabled={create.isPending}>{t('Cancel')}</button>
          <button type="submit" className="btn" disabled={create.isPending}>{create.isPending ? t('Creating…') : t('Create')}</button>
        </div>
      </form>
    </div>
  );
}
