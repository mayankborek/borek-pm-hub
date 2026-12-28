import type { Role } from '@/features/auth/types';

/** Single source of truth for URLs. Never hardcode paths in components. */
export const paths = {
  login: '/login',
  setPassword: '/set-password',
  forgotPassword: '/forgot-password',
  dashboard: '/dashboard',
  blockedTasks: '/dashboard/blocked-tasks',
  overdueTasks: '/dashboard/overdue-tasks',
  allChangeRequests: '/change-requests',
  myWork: '/my-work',
  portfolioHealth: '/portfolio-health',
  projects: '/projects',
  projectNew: '/projects/new',
  project: (id: string) => `/projects/${id}`,
  projectEdit: (id: string) => `/projects/${id}/edit`,
  projectBoard: (id: string) => `/projects/${id}/board`,
  projectList: (id: string) => `/projects/${id}/list`,
  projectMembers: (id: string) => `/projects/${id}/members`,
  projectMilestones: (id: string) => `/projects/${id}/milestones`,
  projectSettings: (id: string) => `/projects/${id}/settings`,
  projectSettingsPeople: (id: string) => `/projects/${id}/settings/people`,
  projectMember: (id: string, userId: string) => `/projects/${id}/settings/people/${userId}`,
  projectChangeRequests: (id: string) => `/projects/${id}/change-requests`,
  projectRequirement: (id: string, requirementId: string) => `/projects/${id}/change-requests/requirements/${requirementId}`,
  projectChangeRequest: (id: string, crId: string) => `/projects/${id}/change-requests/${crId}`,
  projectReports: (id: string) => `/projects/${id}/reports`,
  projectDataCenter: (id: string) => `/projects/${id}/data-management-center`,
  projectReport: (id: string, reportId: string) => `/projects/${id}/reports/${reportId}`,
  profile: '/profile',
  pmSecurity: '/profile/security',
  pmNotifications: '/profile/notifications',
  pmPreferences: '/profile/preferences',
  preProjects: '/pre-projects',
  preProject: (id: string) => `/pre-projects/${id}`,
  projectOffer: (id: string) => `/projects/${id}/offer`,
  tasks: '/tasks',
  taskNew: '/tasks/new',
  task: (id: string) => `/tasks/${id}`,
  forbidden: '/forbidden',
  clientLogin: '/client/login',
  clientInvitationLink: '/client/invitation',
  clientInvitation: (token: string) => `/client/invitation/${encodeURIComponent(token)}`,
  clientCreateAccount: '/client/create-account',
  clientAccountReady: '/client/account-ready',
  clientAccessUnavailable: '/client/access-unavailable',
  clientHome: '/client',
  clientProfile: '/client/profile',
  clientSecurity: '/client/profile/security',
  clientNotifications: '/client/profile/notifications',
  clientPreferences: '/client/profile/preferences',
  clientProjects: '/client/projects',
  clientAwaitingInput: '/client/awaiting-input',
  clientAllMilestones: '/client/milestones',
  clientAllReports: '/client/reports',
  clientProject: (id: string) => `/client/projects/${id}`,
  clientMilestones: (id: string) => `/client/projects/${id}/milestones`,
  clientReports: (id: string) => `/client/projects/${id}/reports`,
  clientDataCenter: (id: string) => `/client/projects/${id}/data-management-center`,
  clientReport: (id: string, reportId: string) => `/client/projects/${id}/reports/${reportId}`,
  /** A report the client made: preview, edit, send. */
  clientOwnReport: (id: string, reportId: string) => `/client/projects/${id}/reports/own/${reportId}`,
  clientChangeRequests: (id: string) => `/client/projects/${id}/change-requests`,
  /** One request, opened on the project's Change Requests tab. */
  clientChangeRequest: (id: string, requestId: string) => `/client/projects/${id}/change-requests?request=${requestId}`,
  clientContacts: (id: string) => `/client/projects/${id}/contacts`,
  adminUsers: '/admin/users',
  adminUser: (id: string) => `/admin/users/${id}`,
  adminOrganisations: '/admin/organisations',
  adminOrganisationNew: '/admin/organisations/new',
  adminOrganisation: (id: string) => `/admin/organisations/${id}`,
  adminAccess: '/admin/access',
  adminRoles: '/admin/access/roles',
  adminAccessPerson: (userId: string) => `/admin/access/people/${userId}`,
  adminAccessProject: (userId: string, projectId: string) => `/admin/access/people/${userId}/${projectId}`,
  adminPreProjects: '/admin/pre-projects',
  adminPreProject: (id: string) => `/admin/pre-projects/${id}`,
  adminProfile: '/admin/profile',
  adminSecurity: '/admin/profile/security',
  adminNotifications: '/admin/profile/notifications',
  adminPreferences: '/admin/profile/preferences',
  managerHome: '/manager',
  managerSharedReports: '/manager/shared-reports',
  managerUpcomingMilestones: '/manager/upcoming-milestones',
  managerProfile: '/manager/profile',
  managerSecurity: '/manager/profile/security',
  managerNotifications: '/manager/profile/notifications',
  managerPreferences: '/manager/profile/preferences',
  managerProjects: '/manager/projects',
  managerProjectNew: '/manager/projects/new',
  managerProject: (id: string) => `/manager/projects/${id}`,
  /** Milestones of a project live on Project Health, with that project opened. */
  managerMilestones: (id: string) => `/manager/portfolio-health?project=${id}`,
  managerBoard: (id: string) => `/manager/projects/${id}/board`,
  managerBacklog: (id: string) => `/manager/projects/${id}/list`,
  /** Task pages of a Manager: the PM task screens, inside the Manager shell. */
  managerTask: (id: string) => `/manager/tasks/${id}`,
  managerTaskNew: '/manager/tasks/new',
  managerReports: (id: string) => `/manager/projects/${id}/reports`,
  managerDataCenter: (id: string) => `/manager/projects/${id}/data-management-center`,
  managerReport: (id: string, reportId: string) => `/manager/projects/${id}/reports/${reportId}`,
  /** A published status report; the Reports tab above holds the generated ones. */
  managerStatusReport: (id: string, reportId: string) => `/manager/projects/${id}/status-reports/${reportId}`,
  managerChangeRequests: (id: string) => `/manager/projects/${id}/change-requests`,
  managerChangeRequest: (id: string, requestId: string) => `/manager/projects/${id}/change-requests/${requestId}`,
  managerAllChangeRequests: '/manager/change-requests',
  managerStakeholders: (id: string) => `/manager/projects/${id}/stakeholders`,
  managerPreProjects: '/manager/pre-projects',
  managerPreProject: (id: string) => `/manager/pre-projects/${id}`,
  managerOffer: (id: string) => `/manager/projects/${id}/offer`,
  managerPortfolioHealth: '/manager/portfolio-health',
  managerTeam: '/manager/team',
  managerMyTasks: '/manager/my-tasks',
  amHome: '/account-manager',
  amBlockedTasks: '/account-manager/blocked-tasks',
  amOverdueTasks: '/account-manager/overdue-tasks',
  amProfile: '/account-manager/profile',
  amProjects: '/account-manager/projects',
  amProject: (id: string) => `/account-manager/projects/${id}`,
  amTasks: '/account-manager/tasks',
  amPreProjects: '/account-manager/pre-projects',
  amPreProject: (id: string) => `/account-manager/pre-projects/${id}`,
  amOffer: (id: string) => `/account-manager/projects/${id}/offer`,
  amPortfolioHealth: '/account-manager/portfolio-health',
  amAllChangeRequests: '/account-manager/change-requests',
  amBacklog: (id: string) => `/account-manager/projects/${id}/backlog`,
  amChangeRequests: (id: string) => `/account-manager/projects/${id}/change-requests`,
  amChangeRequest: (id: string, requestId: string) => `/account-manager/projects/${id}/change-requests/${requestId}`,
  amMilestones: (id: string) => `/account-manager/portfolio-health?project=${id}`,
  amReports: (id: string) => `/account-manager/projects/${id}/reports`,
  amDataCenter: (id: string) => `/account-manager/projects/${id}/data-management-center`,
  amReport: (id: string, reportId: string) => `/account-manager/projects/${id}/reports/${reportId}`,
  amStakeholders: (id: string) => `/account-manager/projects/${id}/stakeholders`,
  amSecurity: '/account-manager/profile/security',
  amNotifications: '/account-manager/profile/notifications',
  amPreferences: '/account-manager/profile/preferences',
} as const;

/** Client pages carry the invitation token in the query string so the flow can resume at any step. */
export const withInvitation = (path: string, token: string | null) =>
  token ? `${path}?invitation=${encodeURIComponent(token)}` : path;

/** Landing page after sign-in: PM -> dashboard, Developer -> My Work, Client -> Home, Admin -> Users, Account Manager -> Overview, Manager -> Dashboard. */
export const homeFor = (role: Role) =>
  role === 'pm'
    ? paths.dashboard
    : role === 'client'
      ? paths.clientHome
      : role === 'admin'
        ? paths.adminUsers
        : role === 'account_manager'
          ? paths.amHome
          : role === 'manager'
            ? paths.managerHome
            : paths.myWork;

export interface NavItem {
  label: string;
  to: string;
  roles: Role[];
  icon: string;
}

/** Sidebar entries, filtered by the current user's role. The PM's Projects, Project Health and Change Requests are Dashboard tabs (DashboardTabs.tsx). */
export const navItems: NavItem[] = [
  { label: 'Dashboard', to: paths.dashboard, roles: ['pm'], icon: '▦' },
  { label: 'My Task', to: paths.myWork, roles: ['developer'], icon: '✓' },
  { label: 'Pre-Projects', to: paths.preProjects, roles: ['pm'], icon: '◇' },
];