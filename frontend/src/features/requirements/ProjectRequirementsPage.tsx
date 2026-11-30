import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { useProjectContext } from '@/features/projects/ProjectLayout';
import {
  STATUS,
  useCreateRequirement,
  useRequirements,
  useUpdateRequirement,
  type Requirement,
  type RequirementDraft,
} from './requirementsApi';
import './requirements.css';
import './requirementDetail.css';


const toCriteria = (text: string) => text.split('\n').map((l) => l.trim()).filter(Boolean);

/** Requirements list under the Change Requests tab (requirements.html); each row opens the requirement details page. */
export function RequirementsSection() {
  const project = useProjectContext();
  const { t } = usePrefs();
  const list = useRequirements(project.id);
  const [composing, setComposing] = useState(false);

  if (list.isError) return <ErrorState title="We couldn’t load the requirements" onRetry={() => void list.refetch()} />;
  if (!list.data) return <LoadingState title="Loading requirements" />;

  const { items } = list.data;

  return (
    <section className="rql" aria-label={t('Requirements')}>
      <div className="rql-intro">
        <h2>{t('Requirements and acceptance')}</h2>
        <p>{t('Define the outcome first, then link the work and milestone.')}</p>
      </div>

      {composing && <RequirementForm projectId={project.id} onDone={() => setComposing(false)} />}

      <div className="rql-table">
        <table>
          <thead>
            <tr>
              <th style={{ width: '44.5%' }}>{t('Requirement')}</th>
              <th style={{ width: '11.7%' }}>{t('Version')}</th>
              <th style={{ width: '18.6%' }}>{t('Owner')}</th>
              <th>{t('Status')}</th>
            </tr>
          </thead>
          <tbody>
            {items.length === 0 ? (
              <tr><td colSpan={4}>{t('No requirements yet')}</td></tr>
            ) : (
              items.map((r) => (
                <tr key={r.id}>
                  <td><Link to={paths.projectRequirement(project.id, r.id)}>{r.code} · {r.title}</Link></td>
                  <td>{t('Version')} {r.published_version ?? r.current_version}.0</td>
                  <td>{r.owner?.name ?? '—'}</td>
                  <td>{t(STATUS[r.status].label)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="rql-actions">
        <button type="button" className="rql-btn outline" onClick={() => setComposing(true)} disabled={composing}>{t('Create requirement')}</button>
        <Link className="rql-btn primary" to={paths.projectMilestones(project.id)}>{t('Plan milestones')}</Link>
      </div>
    </section>
  );
}

export function RequirementForm({ projectId, requirement, onDone }: { projectId: string; requirement?: Requirement; onDone: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const create = useCreateRequirement(projectId);
  const update = useUpdateRequirement(projectId, requirement as Requirement);
  const latest = requirement?.versions[0];
  const [title, setTitle] = useState(requirement?.title ?? '');
  const [description, setDescription] = useState(latest?.description ?? '');
  const [criteria, setCriteria] = useState(latest?.acceptance_criteria.join('\n') ?? '');
  const [note, setNote] = useState('');
  const [error, setError] = useState<string>();
  const pending = create.isPending || update.isPending;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(undefined);
    if (!title.trim() || !description.trim()) return setError(t('Add a title and a description.'));
    const draft: RequirementDraft = { title: title.trim(), description: description.trim(), acceptance_criteria: toCriteria(criteria) };
    const opts = {
      onSuccess: () => {
        toast.success(t(requirement ? 'Requirement saved' : 'Requirement created'));
        onDone();
      },
      onError: (err: unknown) => setError(describeApiError(err, t('The requirement could not be saved.'))),
    };
    if (requirement) update.mutate({ ...draft, ...(note.trim() && { change_note: note.trim() }) }, opts);
    else create.mutate(draft, opts);
  };

  return (
    <form className="req-form" onSubmit={submit} noValidate>
      <h3>{t(requirement ? 'Edit requirement' : 'New requirement')}</h3>
      {requirement && latest?.published_at && (
        <p className="req-hint">{t('Changing the content starts a new draft version. The client keeps seeing the published one until you publish.')}</p>
      )}
      <div className="field">
        <label htmlFor="req-title">{t('Title')}</label>
        <input id="req-title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required />
      </div>
      <div className="field">
        <label htmlFor="req-desc">{t('Description')}</label>
        <textarea id="req-desc" value={description} onChange={(e) => setDescription(e.target.value)} rows={4} required />
      </div>
      <div className="field">
        <label htmlFor="req-crit">{t('Acceptance criteria (one per line)')}</label>
        <textarea id="req-crit" value={criteria} onChange={(e) => setCriteria(e.target.value)} rows={4} />
      </div>
      {requirement && (
        <div className="field">
          <label htmlFor="req-note">{t('What changed? (shown to the client)')}</label>
          <textarea id="req-note" value={note} onChange={(e) => setNote(e.target.value)} rows={2} />
        </div>
      )}
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="req-actions">
        <button type="submit" className="btn" disabled={pending}>{pending ? t('Saving…') : t('Save')}</button>
        <button type="button" className="btn secondary" onClick={onDone} disabled={pending}>{t('Cancel')}</button>
      </div>
    </form>
  );
}
