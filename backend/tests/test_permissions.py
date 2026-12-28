"""The permission matrix (architecture section 8): role x action x member/not member/assignee."""

import re
import uuid
from dataclasses import replace
from pathlib import Path

import pytest

from app.auth.permissions import (
    ADMIN_ONLY,
    MANAGER_PAUSED_ACTIONS,
    NOT_FOR_LEADS,
    Action,
    Resource,
    can,
    has_lead_rights,
    require,
    sees_all_projects,
)
from app.common.enums import GlobalRole
from app.core.errors import AppError
from app.users.models import User

PROJECT_ID = uuid.uuid4()
MEMBER = Resource(project_id=PROJECT_ID, is_member=True)
OUTSIDER = Resource(project_id=PROJECT_ID, is_member=False)
LEAD = Resource(project_id=PROJECT_ID, is_member=True, is_project_lead=True)
LEAD_ACTIONS = [
    Action.PROJECT_UPDATE,
    Action.PROJECT_ARCHIVE,
    Action.MEMBER_MANAGE,
    Action.STATUS_MANAGE,
    Action.TASK_EDIT_DETAILS,
    Action.TASK_ASSIGN,
    Action.TASK_ARCHIVE,
    Action.TASK_IMPORT,
]
PROJECT_ACTIONS = [
    *LEAD_ACTIONS,
    Action.PROJECT_VIEW,
    Action.TASK_VIEW,
    Action.TASK_CREATE,
    Action.TASK_COMMENT,
    Action.TASK_EDIT_PRIORITY,
    Action.TASK_EDIT_SCHEDULE,
    Action.TASK_CHANGE_STATUS,
]


def make(role: GlobalRole, *, active: bool = True) -> User:
    return User(id=uuid.uuid4(), name="x", email="x@x", global_role=role.value, is_active=active)


_STAFF_ACTIONS = [a for a in Action if a not in ADMIN_ONLY and a is not Action.CLIENT_PORTAL]


@pytest.mark.parametrize("action", _STAFF_ACTIONS)
def test_manager_can_do_everything_except_administration_in_any_project(action: Action) -> None:
    # My tasks is off for Managers by default (role matrix, Administrator handoff appendix A);
    # the status board is the lead PM's own assessment (BE-03): Managers read it only; change
    # requests are read and comment only (CR 7): no raising, no impact, no decision. Task
    # changes are paused for Managers (Mayank 14.12.2026).
    not_for_managers = (
        Action.MY_TASKS,
        Action.STATUS_BOARD_EDIT,
        Action.CHANGE_REQUEST_SUBMIT,
        Action.CHANGE_REQUEST_DECIDE,
        *MANAGER_PAUSED_ACTIONS,
    )
    expected = action not in not_for_managers
    assert can(make(GlobalRole.MANAGER), action, OUTSIDER) is expected


@pytest.mark.parametrize("action", sorted(MANAGER_PAUSED_ACTIONS, key=lambda a: a.value))
@pytest.mark.parametrize("resource", [OUTSIDER, MEMBER, LEAD], ids=["outsider", "member", "lead"])
def test_manager_task_changes_are_paused_even_as_lead_and_with_a_switch_on(
    action: Action, resource: Resource
) -> None:
    switched_on = Resource(
        project_id=PROJECT_ID,
        is_member=resource.is_member,
        is_project_lead=resource.is_project_lead,
        overrides=((action.value, True),),
    )
    manager = make(GlobalRole.MANAGER)
    assert not can(manager, action, resource)
    assert not can(manager, action, switched_on)


def test_manager_pause_is_only_task_changes() -> None:
    # Reading, comments, sprints, milestones and board columns stay with the Manager; other roles
    # keep their task rights.
    manager = make(GlobalRole.MANAGER)
    for action in (
        Action.TASK_VIEW,
        Action.TASK_COMMENT,
        Action.SPRINT_MANAGE,
        Action.MILESTONE_MANAGE,
        Action.STATUS_MANAGE,
    ):
        assert can(manager, action, OUTSIDER), action
    assert all(a.value.startswith("task:") for a in MANAGER_PAUSED_ACTIONS)
    for action in MANAGER_PAUSED_ACTIONS:
        assert can(make(GlobalRole.PM), action, LEAD), action


@pytest.mark.parametrize(
    "action",
    [a for a in _STAFF_ACTIONS if a not in NOT_FOR_LEADS],
)
def test_pm_who_leads_the_project_can_do_everything_there(action: Action) -> None:
    assert can(make(GlobalRole.PM), action, LEAD)


@pytest.mark.parametrize("action", sorted(NOT_FOR_LEADS))
@pytest.mark.parametrize("role", [GlobalRole.PM, GlobalRole.DEVELOPER])
def test_leading_a_project_gives_no_oversight_across_projects(
    role: GlobalRole, action: Action
) -> None:
    assert not can(make(role), action)
    assert not can(make(role), action, LEAD)


@pytest.mark.parametrize("action", PROJECT_ACTIONS)
def test_pm_outside_the_project_can_do_nothing_there(action: Action) -> None:
    assert not can(make(GlobalRole.PM), action, OUTSIDER)


@pytest.mark.parametrize("action", LEAD_ACTIONS)
def test_pm_who_is_a_plain_member_gets_developer_rights_only(action: Action) -> None:
    assert not can(make(GlobalRole.PM), action, MEMBER)
    assert can(make(GlobalRole.PM), Action.TASK_VIEW, MEMBER)


@pytest.mark.parametrize("role", [GlobalRole.PM, GlobalRole.DEVELOPER, GlobalRole.MANAGER])
def test_only_the_administrator_may_administer_users(role: GlobalRole) -> None:
    assert not can(make(role), Action.ADMIN_USERS)
    assert can(make(GlobalRole.ADMIN), Action.ADMIN_USERS)
    assert not can(make(GlobalRole.ADMIN, active=False), Action.ADMIN_USERS)


@pytest.mark.parametrize(
    "action",
    [
        a
        for a in Action
        if a not in ADMIN_ONLY
        and a
        not in (
            Action.ORGANISATION_VIEW,
            Action.SCHEDULE_MANAGE,
            Action.ACCESS_OVERVIEW,
            Action.PREPROJECT_VIEW,  # the Administrator sees all Pre-Projects, to configure them
        )
    ],
)
def test_administrator_has_no_access_to_project_data(action: Action) -> None:
    admin = make(GlobalRole.ADMIN)
    assert not can(admin, action)
    assert not can(admin, action, MEMBER)
    assert not sees_all_projects(admin)
    assert not has_lead_rights(admin)


def test_client_can_only_use_the_client_portal() -> None:
    client = make(GlobalRole.CLIENT)
    for action in Action:
        assert can(client, action, MEMBER) is (action is Action.CLIENT_PORTAL), action
    assert not can(make(GlobalRole.CLIENT, active=False), Action.CLIENT_PORTAL)


@pytest.mark.parametrize("role", [r for r in GlobalRole if r is not GlobalRole.CLIENT])
def test_nobody_but_clients_uses_the_client_portal(role: GlobalRole) -> None:
    assert not can(make(role), Action.CLIENT_PORTAL, MEMBER)


def test_account_manager_rights_follow_the_role_guide() -> None:
    manager = make(GlobalRole.ACCOUNT_MANAGER)
    assigned = Resource(project_id=PROJECT_ID, is_account_manager=True)
    anywhere = {
        Action.PROJECT_LIST,
        Action.PORTFOLIO_VIEW,
        Action.PORTFOLIO_OVERVIEW_VIEW,  # Portfolio overview tab, their clients' rows (BE-01)
        Action.ORGANISATION_VIEW,
        Action.DASHBOARD_VIEW,
        Action.MY_TASKS,
        Action.PREPROJECT_VIEW,  # their own records (CR 1)
        Action.OFFER_ADD,  # add an offer to them and send it to the PM
    }
    on_project = {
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
        Action.PEOPLE_VIEW,  # People & Access of their client's projects
        Action.DATA_CENTER_USE,  # documents and messages of their clients' projects
        Action.STATUS_BOARD_VIEW,  # Portfolio overview status board, read only (BE-03)
    }
    assert {a for a in Action if can(manager, a, assigned)} == anywhere | on_project
    # a member of a project (not their client's): the developer member's rights, never a lead's
    as_member = {Action.PROJECT_VIEW, Action.TASK_VIEW, Action.TASK_CREATE}
    as_member |= {Action.TASK_COMMENT, Action.TASK_LINK}
    assert {a for a in Action if can(manager, a, MEMBER)} == anywhere | as_member
    lead_row = Resource(project_id=PROJECT_ID, is_member=True, is_project_lead=True)
    assert not can(manager, Action.STATUS_MANAGE, lead_row)
    assert not can(manager, Action.PROJECT_UPDATE, lead_row)
    own = Resource(
        project_id=PROJECT_ID, is_member=True, assignee_id=manager.id, creator_id=manager.id
    )
    assert can(manager, Action.TASK_CHANGE_STATUS, own)
    assert can(manager, Action.TASK_EDIT_SCHEDULE, own)
    # neither client nor member: nothing on the project
    outside = Resource(project_id=PROJECT_ID)
    assert {a for a in Action if can(manager, a, outside)} == anywhere
    # every internal project: read only (Mayank 11.12.2026)
    internal = Resource(project_id=PROJECT_ID, is_internal_reader=True)
    reads = {
        Action.PROJECT_VIEW,
        Action.TASK_VIEW,
        Action.REPORT_VIEW,
        Action.STAKEHOLDER_VIEW,
        Action.CHANGE_REQUEST_VIEW,
        Action.STATUS_BOARD_VIEW,
    }
    assert {a for a in Action if can(manager, a, internal)} == anywhere | reads
    # an internal project they are also a member of: the reads plus the developer member's
    internal_member = Resource(project_id=PROJECT_ID, is_member=True, is_internal_reader=True)
    assert {a for a in Action if can(manager, a, internal_member)} == (anywhere | reads | as_member)


@pytest.mark.parametrize("role", [r for r in GlobalRole if r is not GlobalRole.ACCOUNT_MANAGER])
def test_the_internal_reader_flag_gives_other_roles_nothing(role: GlobalRole) -> None:
    flag_only = Resource(project_id=PROJECT_ID, is_internal_reader=True)
    plain = Resource(project_id=PROJECT_ID)
    user = make(role)
    assert {a for a in Action if can(user, a, flag_only)} == {
        a for a in Action if can(user, a, plain)
    }


def test_report_and_stakeholder_reading_follows_managing() -> None:
    for action in (Action.REPORT_VIEW, Action.STAKEHOLDER_VIEW):
        assert can(make(GlobalRole.MANAGER), action)
        assert can(make(GlobalRole.PM), action, LEAD)
        assert not can(make(GlobalRole.PM), action, MEMBER)
        assert not can(make(GlobalRole.DEVELOPER), action, MEMBER)
        assert not can(make(GlobalRole.CLIENT), action, MEMBER)
        assert not can(make(GlobalRole.ADMIN), action)


def test_only_leads_managers_and_the_clients_account_manager_change_project_status() -> None:
    assert can(make(GlobalRole.PM), Action.PROJECT_STATUS, LEAD)
    assert not can(make(GlobalRole.PM), Action.PROJECT_STATUS, MEMBER)
    assert can(make(GlobalRole.MANAGER), Action.PROJECT_STATUS)
    assert not can(make(GlobalRole.DEVELOPER), Action.PROJECT_STATUS, LEAD)
    assert not can(make(GlobalRole.ADMIN), Action.PROJECT_STATUS, LEAD)


@pytest.mark.parametrize("resource", [LEAD, MEMBER])
def test_a_pm_never_handles_money(resource: Resource) -> None:
    assert not can(make(GlobalRole.PM), Action.FINANCE_MANAGE, resource)


@pytest.mark.parametrize(
    "action",
    [
        Action.PROJECT_CREATE,
        Action.PROJECT_UPDATE,
        Action.PROJECT_ARCHIVE,
        Action.MEMBER_MANAGE,
        Action.TASK_EDIT_DETAILS,
        Action.TASK_ASSIGN,
        Action.TASK_ARCHIVE,
        Action.TASK_IMPORT,
        Action.DASHBOARD_VIEW,
    ],
)
def test_developer_cannot_use_pm_only_actions_even_as_member(action: Action) -> None:
    assert not can(make(GlobalRole.DEVELOPER), action, MEMBER)


@pytest.mark.parametrize("action", [Action.PROJECT_LIST, Action.MY_TASKS])
def test_developer_can_list_projects_and_see_my_tasks(action: Action) -> None:
    assert can(make(GlobalRole.DEVELOPER), action)


@pytest.mark.parametrize("action", [Action.PROJECT_VIEW, Action.TASK_VIEW, Action.TASK_CREATE])
def test_developer_needs_membership_to_view_or_create(action: Action) -> None:
    developer = make(GlobalRole.DEVELOPER)
    assert can(developer, action, MEMBER)
    assert not can(developer, action, OUTSIDER)
    assert not can(developer, action)


def test_developer_changes_status_only_on_own_task_in_a_member_project() -> None:
    developer = make(GlobalRole.DEVELOPER)
    own = Resource(project_id=PROJECT_ID, is_member=True, assignee_id=developer.id)
    someone_elses = Resource(project_id=PROJECT_ID, is_member=True, assignee_id=uuid.uuid4())
    unassigned = Resource(project_id=PROJECT_ID, is_member=True)
    no_longer_member = Resource(project_id=PROJECT_ID, is_member=False, assignee_id=developer.id)
    assert can(developer, Action.TASK_CHANGE_STATUS, own)
    assert not can(developer, Action.TASK_CHANGE_STATUS, someone_elses)
    assert not can(developer, Action.TASK_CHANGE_STATUS, unassigned)
    assert not can(developer, Action.TASK_CHANGE_STATUS, no_longer_member)


def test_only_pm_and_project_lead_manage_statuses() -> None:
    developer = make(GlobalRole.DEVELOPER)
    lead = Resource(project_id=PROJECT_ID, is_member=True, is_project_lead=True)
    assert can(developer, Action.STATUS_MANAGE, lead)
    assert not can(developer, Action.STATUS_MANAGE, MEMBER)  # plain member
    assert not can(developer, Action.STATUS_MANAGE, OUTSIDER)
    assert not can(developer, Action.STATUS_MANAGE)
    not_member_any_more = Resource(project_id=PROJECT_ID, is_member=False, is_project_lead=True)
    assert not can(developer, Action.STATUS_MANAGE, not_member_any_more)


@pytest.mark.parametrize("role", list(GlobalRole))
def test_inactive_user_can_do_nothing(role: GlobalRole) -> None:
    assert not can(make(role, active=False), Action.PROJECT_LIST)


def test_unknown_role_can_do_nothing() -> None:
    user = make(GlobalRole.PM)
    user.global_role = "ghost"
    assert not can(user, Action.PROJECT_LIST)
    assert not can(user, Action.ADMIN_USERS)


def test_require_returns_404_for_a_non_member_and_403_for_a_member() -> None:
    developer = make(GlobalRole.DEVELOPER)
    with pytest.raises(AppError) as hidden:
        require(developer, Action.PROJECT_VIEW, OUTSIDER)
    assert hidden.value.status_code == 404
    with pytest.raises(AppError) as forbidden:
        require(developer, Action.PROJECT_UPDATE, MEMBER)
    assert forbidden.value.status_code == 403
    assert forbidden.value.code == "FORBIDDEN"


def test_require_returns_403_when_there_is_no_project_in_play() -> None:
    with pytest.raises(AppError) as error:
        require(make(GlobalRole.DEVELOPER), Action.PROJECT_CREATE)
    assert error.value.status_code == 403


def test_require_passes_silently_when_allowed() -> None:
    require(make(GlobalRole.PM), Action.PROJECT_CREATE)


def test_developer_changes_priority_only_on_own_task() -> None:
    developer = make(GlobalRole.DEVELOPER)
    own = Resource(project_id=PROJECT_ID, is_member=True, assignee_id=developer.id)
    someone_elses = Resource(project_id=PROJECT_ID, is_member=True, assignee_id=uuid.uuid4())
    unassigned = Resource(project_id=PROJECT_ID, is_member=True)
    no_longer_member = Resource(project_id=PROJECT_ID, is_member=False, assignee_id=developer.id)
    assert can(developer, Action.TASK_EDIT_PRIORITY, own)
    assert not can(developer, Action.TASK_EDIT_PRIORITY, someone_elses)
    assert not can(developer, Action.TASK_EDIT_PRIORITY, unassigned)
    assert not can(developer, Action.TASK_EDIT_PRIORITY, no_longer_member)


# --- role helpers (S2-01): today they mean exactly "is a PM" -------------------------------------


@pytest.mark.parametrize(
    ("role", "sees_all", "leads_own_project"),
    [
        (GlobalRole.MANAGER, True, True),
        (GlobalRole.PM, False, True),
        (GlobalRole.DEVELOPER, False, False),
    ],
)
def test_role_helpers(role: GlobalRole, sees_all: bool, leads_own_project: bool) -> None:
    user = make(role)
    assert sees_all_projects(user) is sees_all
    assert has_lead_rights(user) is sees_all  # without being lead: only who sees everything
    assert has_lead_rights(user, is_project_lead=True) is leads_own_project


_ROLE_CHECK = re.compile(r"GlobalRole\.[A-Z_]+|global_role\s*[!=]=\s*[\"']")


def test_no_role_comparison_outside_the_permission_module() -> None:
    """New roles must only change `permissions.py`: no other module checks a specific role,
    neither through the enum (`GlobalRole.PM`) nor as a string (`global_role == "pm"`)."""
    app_dir = Path(__file__).resolve().parents[1] / "app"
    allowed = {
        app_dir / "auth" / "permissions.py",
        app_dir / "auth" / "policy.py",  # the role matrix defaults (Administrator handoff)
        app_dir / "common" / "enums.py",
    }
    offenders = [
        f"{path.relative_to(app_dir)}:{number}"
        for path in app_dir.rglob("*.py")
        if path not in allowed
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if _ROLE_CHECK.search(line)
    ]
    assert offenders == []


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        (GlobalRole.MANAGER, True),
        (GlobalRole.PM, True),
        (GlobalRole.ACCOUNT_MANAGER, True),
        (GlobalRole.DEVELOPER, False),
        (GlobalRole.CLIENT, False),
        (GlobalRole.ADMIN, False),
    ],
)
def test_portfolio_overview_is_for_managers_pms_and_account_managers(
    role: GlobalRole, expected: bool
) -> None:
    # BE-01: the tab is a role right; being in a project (own or other) never changes it. Which
    # rows each role gets is `overview_project_ids()` (tested on the endpoints).
    for resource in (None, LEAD, MEMBER, OUTSIDER):
        assert can(make(role), Action.PORTFOLIO_OVERVIEW_VIEW, resource) is expected, resource
    assert not can(make(role, active=False), Action.PORTFOLIO_OVERVIEW_VIEW)
    if not expected:
        with pytest.raises(AppError) as refused:
            require(make(role), Action.PORTFOLIO_OVERVIEW_VIEW)
        assert refused.value.status_code == 403


def test_a_manager_who_leads_the_project_can_still_decide_its_change_requests() -> None:
    """A Manager reads and comments on others' requests (CR 7), but a project the Manager leads
    themselves keeps its open requests decidable: otherwise nobody could ever decide them."""
    manager = make(GlobalRole.MANAGER)
    leading = Resource(project_id=PROJECT_ID, is_member=True, is_project_lead=True)
    for action in (Action.CHANGE_REQUEST_SUBMIT, Action.CHANGE_REQUEST_DECIDE):
        assert can(manager, action, leading)
        assert not can(manager, action, MEMBER)
        assert not can(manager, action)


def test_on_a_client_project_only_its_account_manager_reviews_change_requests() -> None:
    """Final Changes 6: not even a switch lets a lead or Manager step around the client."""
    on = ((Action.CHANGE_REQUEST_DECIDE.value, True),)
    lead = Resource(
        project_id=PROJECT_ID, is_member=True, is_project_lead=True, is_client_project=True
    )
    own = Resource(project_id=PROJECT_ID, is_account_manager=True, is_client_project=True)
    for role in (GlobalRole.PM, GlobalRole.MANAGER, GlobalRole.DEVELOPER):
        assert not can(make(role), Action.CHANGE_REQUEST_DECIDE, lead)
        assert not can(make(role), Action.CHANGE_REQUEST_DECIDE, replace(lead, overrides=on))
    am = make(GlobalRole.ACCOUNT_MANAGER)
    assert can(am, Action.CHANGE_REQUEST_DECIDE, own)
    # an administrator can still switch it off for one person
    off = ((Action.CHANGE_REQUEST_DECIDE.value, False),)
    assert not can(am, Action.CHANGE_REQUEST_DECIDE, replace(own, overrides=off))
    # a plain member, or another client's Account Manager
    assert not can(am, Action.CHANGE_REQUEST_DECIDE, replace(lead, overrides=on))
    # internal projects: the lead, and never an Account Manager
    assert can(
        make(GlobalRole.PM), Action.CHANGE_REQUEST_DECIDE, replace(lead, is_client_project=False)
    )
    inside = Resource(project_id=PROJECT_ID, is_internal_reader=True)
    assert not can(am, Action.CHANGE_REQUEST_DECIDE, inside)
