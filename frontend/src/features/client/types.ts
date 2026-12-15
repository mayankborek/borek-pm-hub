import type { ProjectStatus } from '@/features/projects/types';
import type { TaskStats } from '@/features/projects/taskStatsApi';

export type ClientHealth = 'on_track' | 'at_risk' | 'off_track';
export type MilestoneState = 'done' | 'late' | 'revised' | 'at_risk' | 'in_progress' | 'planned';
export type ChangeRequestStatus = 'pending' | 'in_review' | 'approved' | 'declined';

export interface ClientMilestone {
  id: string;
  /** Short reference shown on the milestone card, e.g. M-01. */
  code: string;
  name: string;
  /** ISO date (YYYY-MM-DD). */
  dueDate: string;
  state: MilestoneState;
  /** 100 once reached; null = not available (never guessed from tasks). */
  progress: number | null;
  /** A new date asked for by a change request that is still open. */
  requestedDate?: string;
  /** The date before an approved change request moved it (state `revised`). */
  originalDueDate?: string;
  changeRequestRef?: string;
}

export type ProjectTaskStatus = 'To do' | 'In progress' | 'Code review' | 'Testing' | 'Blocked';

/** A task due date shown on the Account Manager roadmap. */
export interface ProjectTask {
  id: string;
  /** Ticket reference, shown before the title when present, e.g. BFL-112. */
  ref?: string;
  title: string;
  /** The project's own status name (workflows are custom per project). */
  status: string;
  /** ISO date (YYYY-MM-DD). */
  dueDate: string;
}

export type WorkPriority = 'highest' | 'high' | 'medium' | 'low' | 'lowest';

/** Any task of a project (done or not), for the Account Manager's task list, backlog, board and overview. */
export interface WorkItem {
  id: string;
  ref: string;
  title: string;
  /** The project's own status name. */
  status: string;
  done: boolean;
  /** The status category (backlog, todo, in_progress, blocked, done ...), which sets the Board column tone. */
  category?: string;
  priority: WorkPriority;
  /** ISO date (YYYY-MM-DD); null = no due date. */
  dueDate: string | null;
  assignee: string | null;
}

export interface ClientChangeRequest {
  id?: string;
  ref: string;
  title: string;
  status: ChangeRequestStatus;
}

export interface ClientReport {
  id: string;
  title: string;
  /** ISO date the report is about. */
  reportDate: string;
  /** ISO date-time it was published to the client. */
  publishedAt: string;
  health: ClientHealth;
  summary: string;
  /** Progress the report shared; null when it shared none. */
  progress: number | null;
}

export interface ClientContact {
  name: string;
  role: string;
  email: string;
  phone?: string;
  /** Set for contacts of the stakeholder register (the project leads have none): what an edit saves to. */
  stakeholderId?: string;
  version?: number;
}

export interface ClientNotification {
  id: string;
  headline: string;
  meta: string;
  /** App path the notification opens. */
  to: string;
  unread: boolean;
}

export interface ClientUpdate {
  id: string;
  title: string;
  meta: string;
  /** What it is about, without the project name. */
  item?: string;
}

export interface ClientProject {
  id: string;
  /** Reference shown on the projects list, e.g. BF-024. */
  code: string;
  name: string;
  category: string;
  /** The client organisation, for portfolios that span several. */
  organisation?: string;
  /** An internal project (no client). Account Managers read these, they never change them. */
  internal?: boolean;
  /** ISO dates. */
  startDate: string | null;
  dueDate: string | null;
  /** Open items waiting on the client. */
  clientActions: number;
  /** Optional line under the progress bar on the dashboard; falls back to the next milestone. */
  note?: string;
  /** The PM's latest written update. */
  latestUpdate?: { text: string; date: string };
  /** From the newest published report; null until the first one is published. */
  health: ClientHealth | null;
  /** Latest progress the PM published, not live task data; null = not published yet. */
  progress: number | null;
  publishedOn: string | null;
  publishedBy: { name: string; role: string } | null;
  /** The project lead's name; null = not assigned yet. */
  projectManager?: string | null;
  contacts: ClientContact[];
  milestones: ClientMilestone[];
  tasks?: ProjectTask[];
  /** Every task, for Account Managers only. */
  workItems?: WorkItem[];
  /** Project members (name), for Account Managers only. */
  teamSize?: number;
  /** The project's own status (planned, active, ...). */
  status?: ProjectStatus;
  /** Exact task counts from GET /projects/{id}/task-stats, for Account Managers only; null if the call failed. */
  taskStats?: TaskStats | null;
  changeRequests: ClientChangeRequest[];
  reports: ClientReport[];
  /** Client portal only: what happened on this project, newest first. */
  activity?: ClientUpdate[];
}

export interface ClientPortalData {
  /** The date the portal treats as "today" (milestones before it are behind us). */
  today: string;
  /** The client organisation the projects belong to. */
  organisation: string;
  notifications: ClientNotification[];
  updates: ClientUpdate[];
  projects: ClientProject[];
  /** Client dashboard only: the server's own counts. */
  kpis?: { activeProjects: number; sharedReports: number };
  /** Client dashboard only: the report that arrived last, written by hand or generated and shared. */
  latestReport?: { id: string; title: string; publishedAt: string; projectId: string; projectName: string } | null;
}
