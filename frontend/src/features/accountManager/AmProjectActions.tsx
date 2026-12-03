import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useAuth } from '@/features/auth/AuthContext';
import { parseApiError, projectKeys, useAddMember, useProject } from '@/features/projects/projectsApi';
import { PROJECT_STATUSES, type ProjectStatus } from '@/features/projects/types';
import { STATUS_LABEL } from '@/features/projects/projectUi';
import { useSay } from './AccountManagerLayout';

/**
 * What an Account Manager may do to a project of their client (role guide): change its status and join it as a
 * member (never as lead). Status goes alone in the PATCH, which is the only edit they have.
 */
export function AmProjectActions({ projectId }: { projectId: string }) {
  const { t } = usePrefs();
  const say = useSay();
  const me = useAuth().user;
  const qc = useQueryClient();
  const { data: project } = useProject(projectId);
  const join = useAddMember(projectId);
  const refresh = () => Promise.all([qc.invalidateQueries({ queryKey: projectKeys.all }), qc.invalidateQueries({ queryKey: ['client-portal'] })]);
  const change = useMutation({
    mutationFn: (status: ProjectStatus) =>
      api(`/projects/${projectId}`, { method: 'PATCH', body: JSON.stringify({ version: project?.version, status }) }),
    onSettled: () => refresh(),
  });
  if (!project || !me) return null;

  const isMember = !!project.members?.some((m) => m.user_id === me.id);
  const fail = (err: unknown) => say(t(parseApiError(err).message));

  return (
    <div className="am-actions">
      <label>
        <span>{t('Project status')}</span>
        <select
          className="input"
          value={project.status}
          disabled={change.isPending}
          onChange={(e) => change.mutate(e.target.value as ProjectStatus, { onSuccess: () => say(t('Project status updated')), onError: fail })}
        >
          {PROJECT_STATUSES.map((s) => (
            <option key={s} value={s}>{t(STATUS_LABEL[s])}</option>
          ))}
        </select>
      </label>
      {isMember ? (
        <span className="am-member">{t('You are a member of this project')}</span>
      ) : (
        <button
          type="button"
          className="btn primary"
          disabled={join.isPending}
          onClick={() => join.mutate(me.id, { onSuccess: () => refresh().then(() => say(t('You joined the project'))), onError: fail })}
        >
          {t(join.isPending ? 'Joining…' : 'Join project')}
        </button>
      )}
    </div>
  );
}
