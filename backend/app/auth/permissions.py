"""WHAT a user may do: the single `can()` function (architecture section 8).

Every endpoint calls `require()`; nothing else decides permissions. The caller loads the facts
about the resource (is the user a member, who is the assignee) and passes them in `Resource`,
so this module stays free of database access and is easy to test.
"""

import uuid
from dataclasses import dataclass, replace
from enum import StrEnum

from sqlalchemy import ColumnElement

from app.auth.policy import role_policy_allows
from app.common.enums import GlobalRole
from app.core.errors import AppError
from app.users.models import User


class Action(StrEnum):
    # Pre-Projects tab and the Project Offer on them (CR 1, CR 2). Which records a person sees is
    # decided per record (app.preprojects.access); these say whether the role has the tab at all.
    PREPROJECT_VIEW = "preproject:view"
    PREPROJECT_EDIT = "preproject:edit"
    # Add, lock and send a Project Offer: the Manager and the client's Account Manager. The PM
    # only accepts it (PREPROJECT_EDIT on their own record).
    OFFER_ADD = "offer:add"
    PROJECT_CREATE = "project:create"
    PROJECT_UPDATE = "project:update"
    PROJECT_ARCHIVE = "project:archive"
    # Only the project's status (PATCH with `status` alone): leads, Managers and the client's
    # Account Manager (Account Manager role guide). Every other project field is PROJECT_UPDATE.
    PROJECT_STATUS = "project:status"
    PROJECT_LIST = "project:list"
    PROJECT_VIEW = "project:view"
    MEMBER_MANAGE = "member:manage"
    STATUS_MANAGE = "status:manage"  # add, rename, reorder, delete a project's statuses
    TASK_CREATE = "task:create"
    TASK_EDIT_DETAILS = "task:edit_details"  # title, description, labels, estimate
    TASK_EDIT_PRIORITY = "task:edit_priority"  # PM, or the developer the task is assigned to
    TASK_EDIT_SCHEDULE = "task:edit_schedule"  # start and due date
    TASK_ASSIGN = "task:assign"
    TASK_CHANGE_STATUS = "task:change_status"  # also covers blocked_reason
    TASK_VIEW = "task:view"
    TASK_COMMENT = "task:comment"  # comments and attachments
    TASK_LINK = "task:link"  # add and remove links between tasks (blocks, relates to ...)
    TASK_ARCHIVE = "task:archive"
    TASK_IMPORT = "task:import"  # bring tasks in from a CSV file (Jira transfer)
    MY_TASKS = "task:my_tasks"
    DASHBOARD_VIEW = "dashboard:view"
    USER_LIST = "user:list"  # search users for the assignee picker
    ADMIN_USERS = "admin:users"  # create, edit, deactivate users; invite links (admin only)
    AUDIT_VIEW = "audit:view"  # read the audit log (admin only)
    ORGANISATION_MANAGE = "organisation:manage"  # create, edit, archive; account managers
    ORGANISATION_VIEW = "organisation:view"  # read, for example to pick a project's client
    PORTFOLIO_VIEW = "portfolio:view"  # overview across projects (Manager, Account Manager)
    ACCESS_OVERVIEW = "access:overview"  # who is in which project (Manager)
    STATUS_REPORT_MANAGE = "status_report:manage"  # write and publish; see drafts
    STAKEHOLDER_MANAGE = "stakeholder:manage"  # read and change the register (contact details)
    # Reading only (Mayank 11.12.2026): everyone who manages them, and Account Managers on every
    # internal project. Which reports someone reads is decided in app.project_reports.
    REPORT_VIEW = "report:view"  # generated project reports (/projects/{id}/reports)
    STAKEHOLDER_VIEW = "stakeholder:view"  # the stakeholder register
    FINANCE_MANAGE = "finance:manage"  # read and change budget and entries
    # Create, change, complete and archive phases and milestones (the roadmap). Reading the
    # roadmap is PROJECT_VIEW.
    MILESTONE_MANAGE = "milestone:manage"
    # Change requests: read them, raise one, and review them. Developers have none of these.
    # Clients raise, read and decide theirs through /client/...
    CHANGE_REQUEST_VIEW = "change_request:view"
    CHANGE_REQUEST_SUBMIT = "change_request:submit"
    # Add a comment to a request (the shared conversation or an internal note). The Manager and
    # the Account Manager have this and VIEW, never SUBMIT (Rina 14.12.2026).
    CHANGE_REQUEST_COMMENT = "change_request:comment"
    # Start the review, fill in the impact and, on internal projects, decide: the project lead.
    # On client projects only the client's Account Manager has it, to assess and send to the
    # client; the decision itself is the client's (Final Changes 6).
    CHANGE_REQUEST_DECIDE = "change_request:decide"
    # Requirements: create, edit, publish for client acceptance and archive (leads + Managers).
    # Reading them is PROJECT_VIEW. Clients read and answer through /client/...
    REQUIREMENT_MANAGE = "requirement:manage"
    # Sprints: plan, start, complete, remove them and move tasks in and out (leads + Managers).
    # Reading them is TASK_VIEW.
    SPRINT_MANAGE = "sprint:manage"
    # Risks, issues and decisions: write them (leads + Managers). Reading them is PROJECT_VIEW.
    REGISTER_MANAGE = "register:manage"
    # People & Access: the team, the client's Account Managers and client contacts with their
    # sign-in status (leads, Managers, the client's Account Manager).
    PEOPLE_VIEW = "people:view"
    # Configurable dropdown values (administrator). Reading them: anyone signed in on staff.
    PICKLIST_MANAGE = "picklist:manage"
    # Role permissions matrix and per-person project switches (Administrator handoff 10 + 11).
    ACCESS_POLICY_MANAGE = "access_policy:manage"
    # Team capacity (Manager Role Guide): workload and capacity across people (Managers only),
    # reservations of a project's people (leads + Managers), working schedules (Admin + Managers).
    TEAM_VIEW = "team:view"  # capacity
    TEAM_WORKLOAD = "team:workload"
    RESERVATION_MANAGE = "reservation:manage"
    SCHEDULE_MANAGE = "schedule:manage"
    # Portfolio health status board of a project (client status, team + blockers, BE-03):
    # Managers, the client's Account Manager and the project's lead PM read it; only the lead PM
    # edits it. Managers are refused on purpose (the PM owns the assessment).
    STATUS_BOARD_VIEW = "status_board:view"
    STATUS_BOARD_EDIT = "status_board:edit"
    # The Portfolio overview tab and its cross-project calls (BE-01): Managers (every project),
    # PMs (the projects they lead) and Account Managers (their clients' projects). Which
    # projects each one sees is `overview_project_ids()`; Developers, Clients and Admins: 403.
    PORTFOLIO_OVERVIEW_VIEW = "portfolio_overview:view"
    # Data Management Center of a client project: read and add documents and messages (the project's
    # lead PM, the client's Account Manager, Managers). Clients use it through CLIENT_PORTAL.
    # Always call it through app.data_center.access, which also refuses internal projects.
    DATA_CENTER_USE = "data_center:use"
    # The client portal (/client/...): client contacts only, and only their organisation's
    # external projects. Nobody else, not even the Manager, uses these routes.
    CLIENT_PORTAL = "client:portal"


@dataclass(frozen=True)
class Resource:
    """Facts about the thing being accessed. Leave empty for actions without a project."""

    project_id: uuid.UUID | None = None
    is_member: bool = False
    is_project_lead: bool = False
    is_account_manager: bool = False  # the project's client is assigned to this Account Manager
    # An Account Manager on an internal project: they read every internal project (Mayank
    # 11.12.2026), without being a member.
    is_internal_reader: bool = False
    is_client_project: bool = False  # an external project: its client decides change requests
    assignee_id: uuid.UUID | None = None
    creator_id: uuid.UUID | None = None
    # The user's own switches in this project, per action (Administrator screen 10).
    overrides: tuple[tuple[str, bool], ...] = ()

    def override_for(self, action: "Action") -> bool | None:
        for name, enabled in self.overrides:
            if name == action.value:
                return enabled
        return None


_MANAGER_NOT_ON_CHANGE_REQUESTS = frozenset(
    {Action.CHANGE_REQUEST_SUBMIT, Action.CHANGE_REQUEST_DECIDE}
)
_PM_ONLY = frozenset(
    {
        Action.PROJECT_CREATE,
        Action.PROJECT_UPDATE,
        Action.PROJECT_ARCHIVE,
        Action.MEMBER_MANAGE,
        Action.TASK_EDIT_DETAILS,
        Action.TASK_ASSIGN,
        Action.TASK_ARCHIVE,
        Action.TASK_IMPORT,
        Action.MILESTONE_MANAGE,
        Action.CHANGE_REQUEST_VIEW,
        Action.CHANGE_REQUEST_SUBMIT,
        Action.CHANGE_REQUEST_COMMENT,
        Action.CHANGE_REQUEST_DECIDE,
        Action.REQUIREMENT_MANAGE,
        Action.SPRINT_MANAGE,
        Action.REGISTER_MANAGE,
        Action.PEOPLE_VIEW,
        Action.RESERVATION_MANAGE,
        Action.DATA_CENTER_USE,
        Action.DASHBOARD_VIEW,
        Action.USER_LIST,
    }
)
# A PM has these without being in any project; every other right depends on the project role.
_PM_WITHOUT_PROJECT = frozenset(
    {
        Action.PROJECT_CREATE,
        Action.DASHBOARD_VIEW,
        Action.USER_LIST,
        Action.ORGANISATION_VIEW,
        Action.PORTFOLIO_OVERVIEW_VIEW,  # rows limited to the projects they lead
        Action.PREPROJECT_VIEW,  # only the ones they are the PM of
        Action.PREPROJECT_EDIT,
    }
)
# Oversight across projects and money: never part of a project lead's rights.
NOT_FOR_LEADS = frozenset(
    {
        Action.OFFER_ADD,
        Action.PORTFOLIO_VIEW,
        Action.ACCESS_OVERVIEW,
        Action.FINANCE_MANAGE,
        Action.TEAM_VIEW,
        Action.TEAM_WORKLOAD,
        Action.SCHEDULE_MANAGE,
    }
)
# Account Managers (Account Manager role guide, 26.11.2026): the same workspace as a PM
# (dashboard, My Tasks, projects). On projects of their assigned clients they read delivery and
# handle project status, reports, stakeholders and money. In a project they are a member of,
# they have a developer member's rights; they are never project lead.
_ACCOUNT_MANAGER_ANYWHERE = frozenset(
    {
        Action.PROJECT_LIST,
        Action.PORTFOLIO_VIEW,
        Action.PORTFOLIO_OVERVIEW_VIEW,
        Action.ORGANISATION_VIEW,
        Action.DASHBOARD_VIEW,
        Action.MY_TASKS,
        Action.PREPROJECT_VIEW,  # only the ones they are the AM of, never to edit
        Action.OFFER_ADD,  # on the Pre-Projects they are the AM of, and their clients' projects
    }
)
_ACCOUNT_MANAGER_ON_PROJECT = frozenset(
    {
        Action.PROJECT_VIEW,
        Action.PROJECT_STATUS,
        Action.TASK_VIEW,
        Action.STATUS_REPORT_MANAGE,
        Action.REPORT_VIEW,
        Action.STAKEHOLDER_MANAGE,
        Action.STAKEHOLDER_VIEW,
        Action.FINANCE_MANAGE,
        Action.CHANGE_REQUEST_VIEW,
        Action.CHANGE_REQUEST_COMMENT,
        Action.PEOPLE_VIEW,
        Action.STATUS_BOARD_VIEW,
        Action.DATA_CENTER_USE,
    }
)
# Account Managers read every internal project (Mayank 11.12.2026): overview, tasks, reports
# shared with them, stakeholders, change requests and the status board. Nothing to change there
# (a project they are also a member of adds a developer member's rights).
_ACCOUNT_MANAGER_ON_INTERNAL = frozenset(
    {
        Action.PROJECT_VIEW,
        Action.TASK_VIEW,
        Action.REPORT_VIEW,
        Action.STAKEHOLDER_VIEW,
        Action.CHANGE_REQUEST_VIEW,
        Action.STATUS_BOARD_VIEW,
    }
)
# Developers need project membership for these.
_MEMBER_ACTIONS = frozenset(
    {
        Action.PROJECT_VIEW,
        Action.TASK_VIEW,
        Action.TASK_CREATE,
        Action.TASK_COMMENT,
        Action.TASK_LINK,
    }
)
_ANY_USER = frozenset({Action.PROJECT_LIST, Action.MY_TASKS})
# The administrator can do these and nothing else; nobody else can do them (not even a PM).
ADMIN_ONLY = frozenset(
    {
        Action.ADMIN_USERS,
        Action.AUDIT_VIEW,
        Action.ORGANISATION_MANAGE,
        Action.PICKLIST_MANAGE,
        Action.ACCESS_POLICY_MANAGE,
    }
)
# Managers do not change tasks for now (Mayank 14.12.2026): their screens show tasks read only,
# so the API refuses these too (403), whatever an administrator's switch says. The rights
# themselves stay in the rules above: to give them back, take the action out of this set.
# Not paused: reading, comments and files, sprints, milestones and board columns.
MANAGER_PAUSED_ACTIONS = frozenset(
    {
        Action.TASK_CREATE,
        Action.TASK_IMPORT,
        Action.TASK_EDIT_DETAILS,
        Action.TASK_EDIT_PRIORITY,
        Action.TASK_EDIT_SCHEDULE,
        Action.TASK_ASSIGN,
        Action.TASK_CHANGE_STATUS,
        Action.TASK_LINK,
        Action.TASK_ARCHIVE,
    }
)


# --- role helpers -------------------------------------------------------------------------------
# The only place that maps global roles to "how much of the system" a user sees. Other modules
# call these instead of comparing `global_role`, so new roles change only this block.


def sees_all_projects(user: User) -> bool:
    """Sees every project, including archived ones, in lists, dashboards and project pages."""
    return user.global_role == GlobalRole.MANAGER


def may_lead_projects(user: User) -> bool:
    """A role that can run projects: a PM where they are project lead, a Manager everywhere."""
    return user.global_role in (GlobalRole.PM, GlobalRole.MANAGER)


def has_lead_rights(user: User, *, is_project_lead: bool = False) -> bool:
    """May do the lead's work in this project: edit and assign tasks, manage members, archive
    comments and attachments of others. A developer who is project lead only manages statuses."""
    return sees_all_projects(user) or (user.global_role == GlobalRole.PM and is_project_lead)


def is_admin(user: User) -> bool:
    return user.global_role == GlobalRole.ADMIN


def is_manager(user: User) -> bool:
    return user.global_role == GlobalRole.MANAGER


def is_developer(user: User) -> bool:
    return user.global_role == GlobalRole.DEVELOPER


def is_account_manager(user: User) -> bool:
    return user.global_role == GlobalRole.ACCOUNT_MANAGER


def is_project_manager(user: User) -> bool:
    return user.global_role == GlobalRole.PM


# The roles a Pre-Project is assigned to (the Manager picks them).
PRE_PROJECT_PM_ROLE = GlobalRole.PM
PRE_PROJECT_AM_ROLE = GlobalRole.ACCOUNT_MANAGER
# The role given to contacts added to a client organisation.
CLIENT_CONTACT_ROLE = GlobalRole.CLIENT
# A Borek staff member signing in with Microsoft for the first time: no projects, the
# administrator raises the role later (Mayank 30.11.2026).
NEW_MICROSOFT_STAFF_ROLE = GlobalRole.DEVELOPER


def is_client(user: User) -> bool:
    return user.global_role == GlobalRole.CLIENT


def joins_projects_condition() -> ColumnElement[bool]:
    """SQL condition for the roles that can be project members and get tasks: the project
    workers plus Account Managers (who never lead a project)."""
    return User.global_role.in_(
        [
            GlobalRole.PM.value,
            GlobalRole.DEVELOPER.value,
            GlobalRole.MANAGER.value,
            GlobalRole.ACCOUNT_MANAGER.value,
        ]
    )


def account_manager_condition() -> ColumnElement[bool]:
    """SQL condition for "is an Account Manager" (only they can be assigned to a client)."""
    return User.global_role == GlobalRole.ACCOUNT_MANAGER.value


def client_condition() -> ColumnElement[bool]:
    """SQL condition for "is a client contact" (for example, who sees a project in the portal)."""
    return User.global_role == GlobalRole.CLIENT.value


def pm_condition() -> ColumnElement[bool]:
    """SQL condition for "is a Project Manager" (an organisation's optional PM)."""
    return User.global_role == GlobalRole.PM.value


def manager_condition() -> ColumnElement[bool]:
    """SQL condition for "is a Manager" (oversight notifications)."""
    return User.global_role == GlobalRole.MANAGER.value


def admin_condition() -> ColumnElement[bool]:
    """SQL condition for "is an administrator" (the last-admin rule counts them)."""
    return User.global_role == GlobalRole.ADMIN.value


def works_on_tasks_condition() -> ColumnElement[bool]:
    """SQL condition for the roles that do project work, so the assignee picker lists only them."""
    return User.global_role.in_(
        [GlobalRole.PM.value, GlobalRole.DEVELOPER.value, GlobalRole.MANAGER.value]
    )


def can(user: User, action: Action, resource: Resource | None = None) -> bool:
    """Built-in rules, then the administrator's settings (app.auth.policy): fixed rules win, then
    the user's switch in this project, then their role's matrix switch."""
    if is_manager(user) and action in MANAGER_PAUSED_ACTIONS:
        return False
    if (
        action is Action.CHANGE_REQUEST_DECIDE
        and resource is not None
        and resource.is_client_project
        and not (is_account_manager(user) and resource.is_account_manager)
    ):
        # Fixed rule, before any switch: a lead or Manager can never step around the client.
        return False
    allowed = _built_in(user, action, resource)
    if not user.is_active or is_admin(user) or is_client(user) or action in ADMIN_ONLY:
        return allowed
    if resource is not None and (
        resource.is_member or resource.is_account_manager or sees_all_projects(user)
    ):
        override = resource.override_for(action)
        if override is not None and action not in NOT_FOR_LEADS:
            return override
    if not role_policy_allows(user, action):
        return False
    return allowed


def _built_in(user: User, action: Action, resource: Resource | None) -> bool:
    if not user.is_active:
        return False
    if action is Action.CLIENT_PORTAL or is_client(user):
        # Clients get the portal and nothing else; the portal is for clients only.
        return action is Action.CLIENT_PORTAL and is_client(user)
    if is_admin(user):
        # No project data: denied by default.
        return action in ADMIN_ONLY or action in (
            Action.ORGANISATION_VIEW,
            Action.SCHEDULE_MANAGE,
            Action.ACCESS_OVERVIEW,  # Person access matrix (Administrator handoff 09)
            Action.PREPROJECT_VIEW,  # all of them, for configuration; never to edit
        )
    if action in ADMIN_ONLY:
        return False
    if action is Action.STATUS_BOARD_EDIT:
        # Only a PM who leads this project: not the Manager, not the Account Manager.
        return (
            user.global_role == GlobalRole.PM
            and resource is not None
            and resource.is_member
            and resource.is_project_lead
        )
    if sees_all_projects(user):
        # The Manager reviews change requests read and comment only: impact, status and decision
        # stay with the project lead, and requests are raised by the client or the lead.
        # A Manager who leads the project themselves keeps the lead's rights on it, so a request
        # raised on such a project can still be decided.
        if action in _MANAGER_NOT_ON_CHANGE_REQUESTS:
            return resource is not None and resource.is_project_lead
        return True
    resource = resource or Resource()
    if is_account_manager(user):
        if resource.is_account_manager and action in _ACCOUNT_MANAGER_ON_PROJECT:
            return True
        if (
            action is Action.CHANGE_REQUEST_DECIDE
            and resource.is_account_manager
            and resource.is_client_project
        ):
            return True
        if resource.is_internal_reader and action in _ACCOUNT_MANAGER_ON_INTERNAL:
            return True
        if action in _ACCOUNT_MANAGER_ANYWHERE:
            return True
        if not resource.is_member:
            return False
        # A member of the project: the developer member rules below, never a lead's rights.
        resource = replace(resource, is_project_lead=False)
    if action in NOT_FOR_LEADS:
        return False
    if user.global_role == GlobalRole.PM:
        if action in _PM_WITHOUT_PROJECT:
            return True
        if resource.is_member and has_lead_rights(user, is_project_lead=resource.is_project_lead):
            return True
        # Otherwise rights follow the project role: a plain member is treated like a developer.
    elif user.global_role not in (GlobalRole.DEVELOPER, GlobalRole.ACCOUNT_MANAGER):
        return False
    if action in _ANY_USER:
        return True
    if action in _MEMBER_ACTIONS:
        return resource.is_member
    if action is Action.STATUS_MANAGE:
        return resource.is_member and resource.is_project_lead
    if action is Action.TASK_EDIT_PRIORITY:
        # Never on tasks of other developers or on unassigned tasks.
        return resource.is_member and resource.assignee_id == user.id
    if action is Action.TASK_CHANGE_STATUS:
        # Only on tasks assigned to them (the allowed transitions are checked by the workflow).
        return resource.is_member and resource.assignee_id == user.id
    if action is Action.TASK_EDIT_SCHEDULE:
        # Dates of a task the developer created for themselves (they are creator and assignee).
        return (
            resource.is_member
            and resource.assignee_id == user.id
            and resource.creator_id == user.id
        )
    return False  # everything in _PM_ONLY and anything unknown


def require(user: User, action: Action, resource: Resource | None = None) -> None:
    """Raise 403, or 404 when a non-member should not even learn the project exists."""
    if can(user, action, resource):
        return
    if (
        resource is not None
        and resource.project_id is not None
        and not sees_all_projects(user)
        and not resource.is_member
        and not resource.is_account_manager
        and not resource.is_internal_reader
    ):
        raise AppError(404, "NOT_FOUND", "Project not found.")
    raise AppError(403, "FORBIDDEN", "You do not have permission to do this.")
