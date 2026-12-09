import { useQueryClient } from '@tanstack/react-query';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useAuth } from '@/features/auth/AuthContext';
import { parseApiError, projectKeys, useAddMember, useProject } from '@/features/projects/projectsApi';
import { useSay } from './AccountManagerLayout';

/**
 * What an Account Manager may do to a project of their client (role guide): join it as a member (never as lead).
 */
export function AmProjectActions({ projectId }: { projectId: string }) {
  const { t } = usePrefs();
  const say = useSay();
  const me = useAuth().user;
  const qc = useQueryClient();
  const { data: project } = useProject(projectId);
  const join = useAddMember(projectId);
  const refresh = () => Promise.all([qc.invalidateQueries({ queryKey: projectKeys.all }), qc.invalidateQueries({ queryKey: ['client-portal'] })]);
  if (!project || !me) return null;

  const isMember = !!project.members?.some((m) => m.user_id === me.id);
  const fail = (err: unknown) => say(t(parseApiError(err).message));

  return (
    <div className="am-actions">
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
