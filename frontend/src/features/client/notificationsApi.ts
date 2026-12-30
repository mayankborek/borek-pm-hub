import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/shared/api/client';
import { paths } from '@/app/routes';
import { translate as t } from '@/shared/prefs/translate';
import type { ClientNotification } from './types';

type Role = 'client' | 'account_manager' | 'manager' | 'pm' | 'developer';

/** GET /me/notifications: what happened, built into text here from `type` and `params`. */
interface ApiNotification {
  id: string;
  type: string;
  project: { id: string; code: string; name: string } | null;
  entity_type: string;
  entity_id: string;
  params: Record<string, unknown>;
  actor?: { id: string; name: string } | null;
  created_at?: string;
  read_at: string | null;
}
interface ApiNotificationList {
  items: ApiNotification[];
  unread_count: number;
}

const KEY = ['client-notifications'];

/** "10 minutes ago", "1 hour ago". */
export function ago(iso: string, now = Date.now()): string {
  const secs = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  const rtf = new Intl.RelativeTimeFormat(document.documentElement.lang === 'de' ? 'de' : 'en', { numeric: 'always' });
  if (secs < 60) return rtf.format(-Math.max(1, secs), 'second');
  if (secs < 3600) return rtf.format(-Math.floor(secs / 60), 'minute');
  if (secs < 86400) return rtf.format(-Math.floor(secs / 3600), 'hour');
  return rtf.format(-Math.floor(secs / 86400), 'day');
}

/** The offer the signed-in person sent was accepted; the others who hear about it read which offer it was. */
const isOwnOffer = (n: ApiNotification, userId?: string) => n.type === 'offer.accepted' && !!userId && n.params.sent_by === userId;

function headline(n: ApiNotification, role: Role, userId?: string): string {
  switch (n.type) {
    case 'change_request.review_started':
      return 'Your change request is in review';
    case 'change_request.approval_needed':
      return 'Your approval is needed for a change request';
    case 'change_request.decided':
      // On a client project the client decides, and the team hears about it.
      if (n.params.by_client) return n.params.decision === 'approved' ? 'The client approved a change request' : 'The client declined a change request';
      return n.params.decision === 'approved' ? 'Your change request was approved' : 'Your change request was declined';
    case 'change_request.commented':
      return 'New message on your change request';
    case 'change_request.submitted':
      if (role === 'client') return 'A change request was raised for you';
      return n.params.by_client ? 'The client raised a change request' : 'A change request was raised';
    case 'status_report.published':
      return 'A progress report is available';
    case 'project_report.shared':
      return t('{who} sent you a report', { who: n.actor?.name ?? t('Someone') });
    case 'milestone.shared':
      return 'A milestone was shared with you';
    case 'milestone.moved':
      return 'A milestone date changed';
    case 'milestone.done':
      return 'A milestone was reached';
    case 'requirement.published':
      return 'A requirement is waiting for your answer';
    case 'requirement.answered':
      return 'A requirement was answered';
    case 'milestone.late':
      return 'A milestone is running late';
    case 'task.blocked':
      return t('{task} was blocked', { task: `“${String(n.params.title ?? n.params.key ?? t('A task'))}”` });
    case 'task.commented':
      return t('{who} commented on {task}', { who: n.actor?.name ?? t('Someone'), task: `“${String(n.params.title ?? n.params.key ?? t('a task'))}”` });
    case 'task.mentioned':
      return t('{who} mentioned you in {task}', { who: n.actor?.name ?? t('Someone'), task: `“${String(n.params.title ?? n.params.key ?? t('a task'))}”` });
    case 'task.assigned':
      return t('{who} assigned {task} to you', { who: n.actor?.name ?? t('Someone'), task: `“${String(n.params.title ?? n.params.key ?? t('a task'))}”` });
    case 'task.unassigned':
      return t('{who} unassigned you from {task}', { who: n.actor?.name ?? t('Someone'), task: `“${String(n.params.title ?? n.params.key ?? t('a task'))}”` });
    case 'task.attachment_added':
      return t('{who} attached {file} to {task}', { who: n.actor?.name ?? t('Someone'), file: String(n.params.name ?? t('a file')), task: `“${String(n.params.title ?? n.params.key ?? t('a task'))}”` });
    case 'task.updated':
      return n.params.status
        ? t('{task} moved to {status}', { task: `“${String(n.params.title ?? n.params.key ?? t('A task'))}”`, status: t(String(n.params.status)) })
        : t('{who} updated {task}', { who: n.actor?.name ?? t('Someone'), task: `“${String(n.params.title ?? n.params.key ?? t('a task'))}”` });
    case 'pre_project.assigned':
      return t('{client} was assigned to a Project Manager', { client: String(n.params.client ?? n.params.code ?? t('A Pre-Project')) });
    case 'project_document.added':
      return t('{who} added the document {file}', { who: n.actor?.name ?? t('Someone'), file: `“${String(n.params.name ?? t('a file'))}”` });
    case 'project_message.posted': {
      const who = n.actor?.name ?? t('Someone');
      const text = String(n.params.text ?? '');
      if (text) return t('{who} wrote: {text}', { who, text: `“${text.length > 120 ? `${text.slice(0, 120)}…` : text}”` });
      return Number(n.params.files) > 1
        ? t('{who} sent {n} files', { who, n: Number(n.params.files) })
        : t('{who} sent {file}', { who, file: `“${String(n.params.file ?? t('a file'))}”` });
    }
    case 'offer.sent':
      return t('New offer from {name}', { name: n.actor?.name ?? t('Someone') });
    case 'offer.accepted':
      if (isOwnOffer(n, userId)) return 'Your project offer was accepted';
      return t('The offer for {client} was accepted. The project {name} was created.', { client: String(n.params.client ?? n.params.code ?? ''), name: String(n.params.name ?? n.params.project ?? '') });
    case 'project.member_added':
      return t('You were added to {name}', { name: String(n.params.name ?? t('a project')) });
    case 'status_board.blocker_raised':
      return t(n.params.blocker_status === 'to_discuss' ? '{name} has something to discuss with management' : 'A blocker was raised on {name}', {
        name: String(n.params.name ?? t('a project')),
      });
    default:
      return 'You have a new update';
  }
}

/** Where each role's screens live. Account Managers have no requirement tab. */
const SCREENS = {
  client: {
    projects: () => paths.clientProjects,
    project: paths.clientProject,
    milestones: paths.clientMilestones,
    report: paths.clientReport,
    dataCenter: paths.clientDataCenter,
    changeRequest: paths.clientChangeRequest,
    requirements: paths.clientProject,
  },
  manager: {
    projects: () => paths.managerProjects,
    project: paths.managerProject,
    milestones: paths.managerMilestones,
    report: paths.managerReport,
    dataCenter: paths.managerDataCenter,
    changeRequest: paths.managerChangeRequest,
    requirements: paths.managerProject,
  },
  pm: {
    projects: () => paths.projects,
    project: paths.project,
    milestones: paths.projectMilestones,
    report: paths.projectReport,
    dataCenter: paths.projectDataCenter,
    changeRequest: paths.projectChangeRequest,
    requirements: paths.projectChangeRequests,
  },
  account_manager: {
    projects: () => paths.amProjects,
    project: paths.amProject,
    milestones: paths.amMilestones,
    report: paths.amReport,
    dataCenter: paths.amDataCenter,
    changeRequest: paths.amChangeRequest,
    requirements: paths.amProject,
  },
};

/** The screen the notification is about; falls back to the project overview. */
function target(n: ApiNotification, role: Role): string {
  if (role === 'developer') return n.entity_type === 'task' ? paths.task(n.entity_id) : n.project ? paths.project(n.project.id) : paths.projects;
  const screens = SCREENS[role];
  const project = n.project?.id;
  // Status board blockers are read on Project Health (Mayank, 11.12.2026).
  if (n.type === 'status_board.blocker_raised') {
    if (role === 'manager') return paths.managerPortfolioHealth;
    if (role === 'account_manager') return paths.amPortfolioHealth;
  }
  if (n.entity_type === 'pre_project') {
    return role === 'manager' ? paths.managerPreProject(n.entity_id) : role === 'account_manager' ? paths.amPreProject(n.entity_id) : paths.preProject(n.entity_id);
  }
  if (!project) return screens.projects();
  switch (n.entity_type) {
    case 'task':
      return role === 'pm' ? paths.task(n.entity_id) : role === 'manager' ? paths.managerTask(n.entity_id) : screens.project(project);
    case 'change_request':
      return screens.changeRequest(project, n.entity_id);
    case 'status_report':
    case 'project_report':
      return screens.report(project, n.entity_id);
    case 'project_document':
    case 'project_message':
      return screens.dataCenter(project);
    case 'milestone':
      return screens.milestones(project);
    case 'requirement':
      return role === 'client' ? paths.clientRequirement(n.entity_id) : screens.requirements(project);
    default:
      return screens.project(project);
  }
}

function toItem(n: ApiNotification, role: Role, userId?: string): ClientNotification {
  const text = headline(n, role, userId);
  // The item's code or title, unless the sentence already names it.
  const what = isOwnOffer(n, userId)
    ? [n.params.name ?? n.params.project, n.params.client].filter(Boolean).join(' · ')
    : String((n.type === 'offer.sent' && n.params.client) || (n.params.code ?? n.params.title ?? ''));
  return {
    id: n.id,
    actor: n.actor ?? null,
    headline: text,
    meta: [n.project?.name, !text.includes(what) && what, n.created_at && ago(n.created_at)].filter(Boolean).join(' · '),
    to: target(n, role),
    unread: n.read_at === null,
  };
}

/** The bell's data for a signed-in portal user: newest notifications, unread count and mark-as-read. */
export function useNotificationFeed(role: Role | undefined, userId?: string) {
  const enabled = !!role;
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: KEY,
    enabled,
    queryFn: () => api<ApiNotificationList>('/me/notifications?limit=10'),
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
  });
  const refresh = () => qc.invalidateQueries({ queryKey: KEY });
  const readOne = useMutation({
    mutationFn: (id: string) => api(`/me/notifications/${id}/read`, { method: 'POST' }),
    onSettled: refresh,
  });
  const readAll = useMutation({
    mutationFn: () => api('/me/notifications/read-all', { method: 'POST' }),
    onSettled: refresh,
  });
  return {
    items: role ? (list.data?.items.map((n) => toItem(n, role, userId)) ?? []) : [],
    unread: list.data?.unread_count ?? 0,
    loading: list.isLoading,
    failed: list.isError,
    markRead: (id: string) => readOne.mutate(id),
    /** Opening one: what it is about has changed, so the screen behind it reads it again. */
    refreshScreens: () => {
      for (const key of ['client-cr', 'staff-cr', 'client-portal', 'pre-projects']) void qc.invalidateQueries({ queryKey: [key] });
    },
    markAllRead: () => readAll.mutate(),
  };
}
