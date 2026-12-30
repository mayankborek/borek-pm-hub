"""S2-12: every API route x every kind of user, on the permission layer only.

The test fails when a route has no rule, so a new endpoint cannot ship without one. Behaviour lives
in the feature tests: here "ok" only means the request got past the permission checks.

Each request runs in a savepoint that is rolled back, so an allowed archive or delete does not
change what the next user sees, and the whole matrix stays fast.
"""

import io
import json
import uuid
import zipfile
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.attention.models import AttentionItem
from app.capacity.models import Reservation
from app.change_requests.models import ChangeRequest
from app.common.enums import GlobalRole
from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.data_center.models import ProjectDocument
from app.finance.models import FinanceEntry, ProjectBudget
from app.main import create_app
from app.milestones.models import Milestone, ProjectPhase
from app.organisations.models import Organisation, OrganisationAccountManager
from app.picklists.models import PicklistValue
from app.preprojects.models import PreProject, PreProjectDocument
from app.project_reports.models import ProjectReport
from app.projects.models import Project, ProjectClientContact, ProjectMember
from app.registers.models import RegisterItem
from app.reporting.models import Stakeholder, StatusReport
from app.requirements.models import Requirement, RequirementVersion
from app.sprints.models import Sprint
from app.task_links.models import TaskLink
from app.tasks import statuses
from app.tasks.models import Task, TaskComment
from app.users.models import User
from tests.test_auth import HEADER

API = "/api/v1"
ACTORS = {
    "admin": GlobalRole.ADMIN,
    "manager": GlobalRole.MANAGER,
    "am_own": GlobalRole.ACCOUNT_MANAGER,  # the project's client is assigned to them
    "am_other": GlobalRole.ACCOUNT_MANAGER,
    "pm_lead": GlobalRole.PM,
    "pm_member": GlobalRole.PM,
    "pm_out": GlobalRole.PM,
    "dev_lead": GlobalRole.DEVELOPER,
    "dev_member": GlobalRole.DEVELOPER,  # the assignee, and author of the comment and attachment
    "dev_other": GlobalRole.DEVELOPER,
    "dev_out": GlobalRole.DEVELOPER,
    "client": GlobalRole.CLIENT,
}
# Cannot learn that the project exists: 404 on everything inside it.
OUTSIDERS = {"admin", "am_other", "pm_out", "dev_out", "client"}

READERS = {"manager", "am_own", "pm_lead", "pm_member", "dev_lead", "dev_member", "dev_other"}
WORKERS = READERS - {"am_own"}
LEADS = {"manager", "pm_lead"}
STATUS_MANAGERS = LEADS | {"dev_lead"}
ASSIGNEE = LEADS | {"dev_member"}
OWNERS = LEADS | {"dev_member"}  # lead rights, or the author of the comment or attachment
REPORTERS = LEADS | {"am_own"}
MONEY = {"manager", "am_own"}
CHANGE_PEOPLE = LEADS | {"am_own"}  # read and comment on change requests (CR 7)
CHANGE_LEADS = {"pm_lead"}  # raise and attach files: the project lead only
# The matrix project is a client project: its Account Manager assesses, its client decides.
CHANGE_REVIEWERS = {"am_own"}
# Task changes: Managers are paused for now (Mayank 14.12.2026, MANAGER_PAUSED_ACTIONS).
TASK_WORKERS = WORKERS - {"manager"}
TASK_LEADS = LEADS - {"manager"}
TASK_ASSIGNEE = ASSIGNEE - {"manager"}

PMS = {"pm_lead", "pm_member", "pm_out"}
DEVELOPERS = {"dev_lead", "dev_member", "dev_other", "dev_out"}
ACCOUNT_MANAGERS = {"am_own", "am_other"}
PROJECT_PEOPLE = {"manager"} | PMS | DEVELOPERS
OVERVIEW = {"manager"} | PMS | ACCOUNT_MANAGERS  # Portfolio overview tab (BE-01)
LIST_USERS = PROJECT_PEOPLE | ACCOUNT_MANAGERS

# Pre-Projects (CR 1): the record of the matrix has `pm_lead` as its PM and `am_own` as its AM.
PRE_PROJECT_TAB = {"admin", "manager"} | PMS | ACCOUNT_MANAGERS
PRE_PROJECT_READERS = {"admin", "manager", "pm_lead"} | ACCOUNT_MANAGERS
PRE_PROJECT_DOCUMENT_READERS = PRE_PROJECT_READERS - {"am_other"}
PRE_PROJECT_EDITORS = {"manager", "pm_lead"}  # documents
OFFER_ADDERS = {"manager"} | ACCOUNT_MANAGERS  # add an offer and send it; the PM accepts it
OFFER_ON_PROJECT = {"manager", "pm_lead", "am_own"}  # view
PROJECT_OFFER_ADDERS = {"manager", "am_own"}

# No role rule to test: open to everyone, or to anyone signed in.
NO_ROLE_RULE = {
    ("GET", "/auth/config"),  # public: which sign-in methods the frontend shows
    ("GET", "/auth/dev-users"),
    ("GET", "/auth/me"),
    ("GET", "/me/permissions"),  # any signed-in user: their own role matrix row
    ("POST", "/auth/login"),
    ("POST", "/auth/forgot-password"),  # public: emails a reset link
    ("POST", "/auth/accept-invite"),
    ("POST", "/auth/invite-info"),
    ("POST", "/auth/change-password"),
    ("POST", "/auth/logout"),
    ("GET", "/me/profile"),  # your own profile: anyone signed in
    ("PATCH", "/me/profile"),
    # your own notifications and their settings: anyone signed in (tests/test_notifications.py)
    ("GET", "/me/notifications"),
    ("GET", "/me/notifications/unread-count"),
    ("POST", "/me/notifications/read-all"),
    ("POST", "/me/notifications/{notification_id}/read"),
    ("GET", "/me/notification-settings"),
    ("PUT", "/me/notification-settings"),
}


def _docx() -> bytes:
    """A tiny Word file: the upload only needs a readable .docx."""
    body = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    body += "<w:body><w:p><w:r><w:t>Offer</w:t></w:r></w:p></w:body></w:document>"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", body)
    return buffer.getvalue()


def inside_project(allowed: set[str]) -> dict[str, str]:
    return {a: "ok" if a in allowed else "404" if a in OUTSIDERS else "403" for a in ACTORS}


def everywhere(allowed: set[str]) -> dict[str, str]:
    return {a: "ok" if a in allowed else "403" for a in ACTORS}


@dataclass
class Case:
    method: str
    path: str
    expected: dict[str, str]
    body: dict[str, Any] | None = None
    files: dict[str, Any] | None = None
    data: dict[str, Any] | None = None  # form fields sent with the files
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class World:
    connection: AsyncConnection
    ids: dict[str, uuid.UUID]
    values: dict[str, str]


def cases(w: World) -> list[Case]:
    v = w.values
    csv = {"file": ("t.csv", b"Issue key;Summary\nX-1;One\n", "text/csv")}
    txt = {"file": ("a.txt", b"hello", "text/plain")}
    message = {"files": ("a.txt", b"hello", "text/plain")}
    entry = {"kind": "spend", "amount": "1", "entry_date": "2026-11-06", "description": "x"}
    p = "/projects/{project_id}"
    own = "/client/projects/{project_id}/own-reports"
    t = "/tasks/{task_id}"
    pp = "/pre-projects"
    record = f"{pp}/{{record_id}}"
    plan = {
        "project_name": "From offer",
        "project_code": "PPX",
        "team": [v["dev_other"]],
        "phases": [{"name": "Build", "start_date": "2027-01-04", "end_date": "2027-02-26"}],
        "milestones": [{"title": "Go-live", "due_date": "2027-02-26"}],
    }
    project_plan = {k: plan[k] for k in ("phases", "milestones")}
    docx = {"file": ("offer.docx", _docx(), "application/octet-stream")}
    offer_pdf = {"file": ("offer.pdf", b"%PDF-1.7 not read here", "application/pdf")}
    step = {"version": 999}
    return [
        # projects
        Case("GET", "/projects", everywhere(LIST_USERS)),
        Case("POST", "/projects", everywhere({"manager"} | PMS), {"code": "NEW", "name": "New"}),
        Case("GET", "/projects/categories", everywhere({"manager"} | PMS)),
        Case("GET", p, inside_project(READERS)),
        Case("PATCH", p, inside_project(LEADS), {"version": 999, "name": "x"}),
        Case("DELETE", p, inside_project(LEADS)),
        Case("GET", f"{p}/members", inside_project(READERS)),
        Case("POST", f"{p}/members", inside_project(LEADS), {"user_id": v["dev_out"]}),
        Case(
            "PATCH",
            f"{p}/members/{{user_id}}",
            inside_project(LEADS),
            {"project_role": "project_lead"},
        ),
        Case("DELETE", f"{p}/members/{{user_id}}", inside_project(LEADS)),
        # statuses
        Case("GET", f"{p}/statuses", inside_project(READERS)),
        Case(
            "POST",
            f"{p}/statuses",
            inside_project(STATUS_MANAGERS),
            {"name": "New one", "category": "todo"},
        ),
        Case(
            "PUT",
            f"{p}/statuses/order",
            inside_project(STATUS_MANAGERS),
            {"status_ids": v["status_order"].split(",")},
        ),
        Case(
            "PATCH",
            f"{p}/statuses/{{status_id}}",
            inside_project(STATUS_MANAGERS),
            {"name": "Renamed"},
        ),
        Case(
            "DELETE",
            f"{p}/statuses/{{status_id}}",
            inside_project(STATUS_MANAGERS),
            params={"move_to": v["move_to"]},
        ),
        # tasks of a project
        Case("GET", f"{p}/tasks", inside_project(READERS)),
        Case("GET", f"{p}/tasks", inside_project(READERS), params={"view": "board"}),
        Case("GET", f"{p}/labels", inside_project(READERS)),
        Case("GET", f"{p}/task-stats", inside_project(READERS)),
        Case("POST", f"{p}/tasks", inside_project(TASK_WORKERS), {"title": "x"}),
        Case("GET", f"{p}/tasks/export", inside_project(READERS)),
        Case("POST", f"{p}/tasks/import", inside_project(TASK_LEADS), files=csv),
        # tasks across projects
        Case("GET", "/tasks", everywhere(LIST_USERS)),
        Case("GET", "/tasks/export", everywhere(LIST_USERS)),
        # My tasks is off for Managers by default (role matrix, Administrator handoff appendix A)
        Case("GET", "/me/tasks", everywhere((PROJECT_PEOPLE | ACCOUNT_MANAGERS) - {"manager"})),
        # one task
        Case("GET", t, inside_project(READERS)),
        Case("PATCH", t, inside_project(TASK_LEADS), {"version": 999, "title": "x"}),
        Case("PATCH", t, inside_project(TASK_ASSIGNEE), {"version": 999, "priority": "low"}),
        Case(
            "PATCH",
            t,
            inside_project(TASK_ASSIGNEE),
            {"version": 999, "status_id": v["status_id"]},
        ),
        Case("PATCH", t, inside_project(TASK_LEADS), {"version": 999, "due_date": "2030-01-01"}),
        Case("DELETE", t, inside_project(TASK_LEADS)),
        Case(
            "PUT",
            f"{t}/assignee",
            inside_project(TASK_LEADS),
            {"version": 999, "assignee_id": v["dev_other"]},
        ),
        # task details
        Case("GET", f"{t}/activity", inside_project(READERS)),
        Case("GET", f"{t}/comments", inside_project(READERS)),
        Case("POST", f"{t}/comments", inside_project(WORKERS), {"body": "x"}),
        Case(
            "PATCH", f"{t}/comments/{{comment_id}}", inside_project({"dev_member"}), {"body": "x"}
        ),
        Case("DELETE", f"{t}/comments/{{comment_id}}", inside_project(OWNERS)),
        Case("GET", f"{t}/attachments", inside_project(READERS)),
        Case("POST", f"{t}/attachments", inside_project(WORKERS), files=txt),
        Case(
            "POST",
            f"{t}/attachments/link",
            inside_project(WORKERS),
            {"name": "doc", "url": "https://example.com/x"},
        ),
        Case("GET", f"{t}/attachments/{{attachment_id}}/download", inside_project(READERS)),
        Case("DELETE", f"{t}/attachments/{{attachment_id}}", inside_project(OWNERS)),
        # dashboards and picker
        Case("GET", "/dashboard", everywhere({"manager"} | PMS | ACCOUNT_MANAGERS)),
        Case("GET", "/dashboard/me", everywhere((PROJECT_PEOPLE | ACCOUNT_MANAGERS) - {"manager"})),
        Case("GET", "/users", everywhere({"manager"} | PMS)),
        # administration
        Case("GET", "/admin/users", everywhere({"admin"})),
        Case(
            "POST",
            "/admin/users",
            everywhere({"admin"}),
            {"name": "New", "email": "new@matrix.example", "role": "developer"},
        ),
        Case("GET", "/admin/users/{user_id}", everywhere({"admin"})),
        Case("PATCH", "/admin/users/{user_id}", everywhere({"admin"}), {"name": "Renamed"}),
        Case("POST", "/admin/users/{user_id}/deactivate", everywhere({"admin"})),
        Case("POST", "/admin/users/{user_id}/activate", everywhere({"admin"})),
        Case("POST", "/admin/users/{user_id}/invite", everywhere({"admin"})),
        Case("GET", "/admin/roles", everywhere({"admin"})),
        Case("GET", "/admin/audit-events", everywhere({"admin"})),
        # organisations
        Case("GET", "/organisations", everywhere({"admin", "manager"} | PMS | ACCOUNT_MANAGERS)),
        Case("POST", "/organisations", everywhere({"admin"}), {"name": "Another"}),
        Case(
            "GET",
            "/organisations/{organisation_id}",
            everywhere({"admin", "manager"} | PMS | ACCOUNT_MANAGERS),
        ),
        Case(
            "PATCH",
            "/organisations/{organisation_id}",
            everywhere({"admin"}),
            {"version": 999, "name": "x"},
        ),
        Case("DELETE", "/organisations/{organisation_id}", everywhere({"admin"})),
        Case(
            "PUT",
            "/organisations/{organisation_id}/account-managers",
            everywhere({"admin"}),
            {"user_ids": [v["am_own"]]},
        ),
        Case(
            "PUT",
            "/organisations/{organisation_id}/projects/{project_id}/contacts",
            everywhere({"admin"}),
            {"user_ids": [v["client"]]},
        ),
        # role permissions + project access (Administrator handoff 10 + 11); values are the
        # defaults, so nothing changes for the cases that follow
        Case("GET", "/admin/role-permissions", everywhere({"admin"})),
        Case(
            "PUT",
            "/admin/role-permissions/{policy_role}/{policy_permission}",
            everywhere({"admin"}),
            {"enabled": True},
        ),
        Case("POST", "/admin/role-permissions/{policy_role}/reset", everywhere({"admin"})),
        Case("GET", "/admin/people/{user_id}/project-access", everywhere({"admin"})),
        Case("GET", "/admin/people/{user_id}/project-access/{project_id}", everywhere({"admin"})),
        Case(
            "PUT",
            "/admin/people/{user_id}/project-access/{project_id}/{policy_control}",
            everywhere({"admin"}),
            {"enabled": True},
        ),
        Case(
            "POST",
            "/admin/people/{user_id}/project-access/{project_id}/sections/{policy_section}/reset",
            everywhere({"admin"}),
        ),
        Case("GET", "/organisations/{organisation_id}/members", everywhere({"admin"})),
        Case(
            "POST",
            "/organisations/{organisation_id}/members",
            everywhere({"admin"}),
            {"name": "Contact", "email": "contact@matrix.example"},
        ),
        Case(
            "POST",
            "/organisations/{organisation_id}/members/{member_id}/invite",
            everywhere({"admin"}),
        ),
        Case(
            "DELETE", "/organisations/{organisation_id}/members/{member_id}", everywhere({"admin"})
        ),
        # client portal: client contacts only (the client's own external projects)
        Case("GET", "/client/portal", everywhere({"client"})),
        Case("GET", "/client/projects/{project_id}", everywhere({"client"})),
        Case("GET", "/client/projects/{project_id}/reports/{report_id}", everywhere({"client"})),
        Case(
            "GET", "/client/projects/{project_id}/reports/{report_id}/pdf", everywhere({"client"})
        ),
        Case("GET", "/client/projects/{project_id}/roadmap", everywhere({"client"})),
        Case("GET", "/client/projects/{project_id}/shared-reports", everywhere({"client"})),
        Case(
            "POST",
            "/client/projects/{project_id}/shared-reports",
            everywhere({"client"}),
            {"kind": "other", "title": "Mine", "prompt": "Summarise the project"},
        ),
        Case(
            "GET",
            "/client/projects/{project_id}/shared-reports/{generated_report_id}",
            everywhere({"client"}),
        ),
        Case(
            "GET",
            "/client/projects/{project_id}/shared-reports/{generated_report_id}/pdf",
            everywhere({"client"}),
        ),
        Case("GET", "/client/projects/{project_id}/report-options", everywhere({"client"})),
        Case("GET", own, everywhere({"client"})),
        Case(
            "POST",
            own,
            everywhere({"client"}),
            {"kind": "project_status"},
        ),
        Case(
            "GET",
            f"{own}/{{own_report_id}}",
            everywhere({"client"}),
        ),
        Case(
            "PUT",
            f"{own}/{{own_report_id}}",
            everywhere({"client"}),
            {"version": 999, "kind": "project_status"},
        ),
        Case(
            "POST",
            f"{own}/{{own_report_id}}/share",
            everywhere({"client"}),
            {"version": 999, "audiences": []},
        ),
        Case(
            "GET",
            f"{own}/{{own_report_id}}/pdf",
            everywhere({"client"}),
        ),
        Case(
            "DELETE",
            f"{own}/{{own_report_id}}",
            everywhere({"client"}),
        ),
        Case("GET", "/client/projects/{project_id}/change-requests", everywhere({"client"})),
        Case(
            "POST",
            "/client/projects/{project_id}/change-requests",
            everywhere({"client"}),
            {"title": "x", "description": "y"},
        ),
        Case(
            "GET",
            "/client/projects/{project_id}/change-requests/{request_id}",
            everywhere({"client"}),
        ),
        Case(
            "GET",
            "/client/projects/{project_id}/change-requests/{request_id}/comments",
            everywhere({"client"}),
        ),
        Case(
            "POST",
            "/client/projects/{project_id}/change-requests/{request_id}/comments",
            everywhere({"client"}),
            {"body": "x"},
        ),
        Case(
            "GET",
            "/client/projects/{project_id}/change-requests/{request_id}/attachments",
            everywhere({"client"}),
        ),
        Case(
            "POST",
            "/client/projects/{project_id}/change-requests/{request_id}/attachments",
            everywhere({"client"}),
            files=txt,
        ),
        Case(
            "GET",
            "/client/projects/{project_id}/change-requests/{request_id}/attachments/"
            "{cr_attachment_id}/download",
            everywhere({"client"}),
        ),
        Case("GET", "/client/projects/{project_id}/requirements", everywhere({"client"})),
        Case(
            "GET",
            "/client/projects/{project_id}/requirements/{requirement_id}",
            everywhere({"client"}),
        ),
        Case(
            "POST",
            "/client/projects/{project_id}/requirements/{requirement_id}/response",
            everywhere({"client"}),
            {"version_number": 1, "decision": "accepted"},
        ),
        # Data Management Center: the four roles, on their own routes; only the uploader's role
        # removes (one document was added by the project lead, the other by the client)
        Case("GET", f"{p}/documents", inside_project(CHANGE_PEOPLE)),
        Case("POST", f"{p}/documents", inside_project(CHANGE_PEOPLE), files=txt),
        Case(
            "GET",
            f"{p}/documents/{{pm_document_id}}/download",
            inside_project(CHANGE_PEOPLE),
        ),
        Case("DELETE", f"{p}/documents/{{pm_document_id}}", inside_project({"pm_lead"})),
        Case("GET", "/client/projects/{project_id}/documents", everywhere({"client"})),
        Case("POST", "/client/projects/{project_id}/documents", everywhere({"client"}), files=txt),
        Case(
            "GET",
            "/client/projects/{project_id}/documents/{client_document_id}/download",
            everywhere({"client"}),
        ),
        Case(
            "DELETE",
            "/client/projects/{project_id}/documents/{client_document_id}",
            everywhere({"client"}),
        ),
        Case("GET", f"{p}/messages", inside_project(CHANGE_PEOPLE)),
        Case("POST", f"{p}/messages", inside_project(CHANGE_PEOPLE), files=message),
        Case("GET", "/client/projects/{project_id}/messages", everywhere({"client"})),
        Case(
            "POST", "/client/projects/{project_id}/messages", everywhere({"client"}), files=message
        ),
        # requirements: everyone who sees the project reads them; leads write and publish
        Case("GET", f"{p}/requirements", inside_project(READERS)),
        Case(
            "POST",
            f"{p}/requirements",
            inside_project(LEADS),
            {"title": "x", "description": "y"},
        ),
        Case("GET", f"{p}/requirements/{{requirement_id}}", inside_project(READERS)),
        Case(
            "PATCH", f"{p}/requirements/{{requirement_id}}", inside_project(LEADS), {"version": 999}
        ),
        Case(
            "POST",
            f"{p}/requirements/{{requirement_id}}/publish",
            inside_project(LEADS),
            {"version": 999},
        ),
        Case("DELETE", f"{p}/requirements/{{requirement_id}}", inside_project(LEADS)),
        # change requests: Managers and the client's Account Manager read and comment; only the
        # project lead raises and attaches files, only the Account Manager assesses
        Case("GET", f"{p}/change-requests/{{request_id}}/comments", inside_project(CHANGE_PEOPLE)),
        Case(
            "POST",
            f"{p}/change-requests/{{request_id}}/comments",
            inside_project(CHANGE_PEOPLE),
            {"body": "x", "internal": True},
        ),
        Case(
            "GET", f"{p}/change-requests/{{request_id}}/attachments", inside_project(CHANGE_PEOPLE)
        ),
        Case(
            "POST",
            f"{p}/change-requests/{{request_id}}/attachments",
            inside_project(CHANGE_LEADS),
            files=txt,
        ),
        Case(
            "GET",
            f"{p}/change-requests/{{request_id}}/attachments/{{cr_attachment_id}}/download",
            inside_project(CHANGE_PEOPLE),
        ),
        Case("GET", f"{p}/change-requests", inside_project(CHANGE_PEOPLE)),
        Case(
            "POST",
            f"{p}/change-requests",
            inside_project(CHANGE_LEADS),
            {"title": "x", "description": "y"},
        ),
        Case("GET", f"{p}/change-requests/{{request_id}}", inside_project(CHANGE_PEOPLE)),
        Case(
            "PATCH",
            f"{p}/change-requests/{{request_id}}",
            inside_project(CHANGE_REVIEWERS),
            {"version": 999},
        ),
        Case(
            "POST",
            f"{p}/change-requests/{{request_id}}/start-review",
            inside_project(CHANGE_REVIEWERS),
            {"version": 999},
        ),
        Case(
            "POST",
            f"{p}/change-requests/{{request_id}}/send-to-client",
            inside_project(CHANGE_REVIEWERS),
            {"version": 999},
        ),
        Case(
            "POST",
            "/client/projects/{project_id}/change-requests/{request_id}/decision",
            everywhere({"client"}),
            {"version": 999, "decision": "approved"},
        ),
        Case(
            "POST",
            f"{p}/change-requests/{{request_id}}/decision",
            inside_project(CHANGE_REVIEWERS),  # and then 409 CLIENT_DECIDES
            {"version": 999, "decision": "approved"},
        ),
        # roadmap: everyone who sees the project reads it; leads change it
        Case("GET", f"{p}/roadmap", inside_project(READERS)),
        Case("GET", f"{p}/overview", inside_project(READERS)),
        Case("GET", f"{p}/phases", inside_project(READERS)),
        Case(
            "POST",
            f"{p}/phases",
            inside_project(LEADS),
            {"name": "x", "start_date": "2026-11-01", "end_date": "2026-11-02"},
        ),
        Case("PUT", f"{p}/phases/order", inside_project(LEADS), {"phase_ids": [v["phase_id"]]}),
        Case("GET", f"{p}/phases/{{phase_id}}", inside_project(READERS)),
        Case("PATCH", f"{p}/phases/{{phase_id}}", inside_project(LEADS), {"version": 999}),
        Case("DELETE", f"{p}/phases/{{phase_id}}", inside_project(LEADS)),  # 409: has a milestone
        Case("GET", f"{p}/milestones", inside_project(READERS)),
        Case(
            "POST",
            f"{p}/milestones",
            inside_project(LEADS),
            {"name": "x", "due_date": "2026-11-20"},
        ),
        Case("GET", f"{p}/milestones/{{milestone_id}}", inside_project(READERS)),
        Case("PATCH", f"{p}/milestones/{{milestone_id}}", inside_project(LEADS), {"version": 999}),
        Case("DELETE", f"{p}/milestones/{{milestone_id}}", inside_project(LEADS)),
        # sprints: everyone who sees the tasks reads them; leads plan, start and complete them
        Case("GET", f"{p}/sprints", inside_project(READERS)),
        Case("POST", f"{p}/sprints", inside_project(LEADS), {"name": "x"}),
        Case(
            "POST",
            f"{p}/sprints/move-tasks",
            inside_project(LEADS),
            {"task_ids": [v["task_id"]], "sprint_id": v["sprint_id"]},
        ),
        Case("GET", f"{p}/sprints/{{sprint_id}}", inside_project(READERS)),
        Case("PATCH", f"{p}/sprints/{{sprint_id}}", inside_project(LEADS), {"version": 999}),
        Case("POST", f"{p}/sprints/{{sprint_id}}/start", inside_project(LEADS), {"version": 999}),
        Case(
            "POST", f"{p}/sprints/{{sprint_id}}/complete", inside_project(LEADS), {"version": 999}
        ),
        Case("DELETE", f"{p}/sprints/{{sprint_id}}", inside_project(LEADS)),
        # task links: readers see them; people who work on tasks add and remove them
        Case("GET", f"{t}/links", inside_project(READERS)),
        Case(
            "POST",
            f"{t}/links",
            inside_project(TASK_WORKERS),
            {"kind": "blocks", "task_id": v["second_task_id"]},
        ),
        Case("DELETE", f"{t}/links/{{link_id}}", inside_project(TASK_WORKERS)),
        # report blocker: like a status change (the assignee or a lead)
        Case(
            "POST",
            f"{t}/report-blocker",
            inside_project(TASK_ASSIGNEE),
            {"version": 999, "reason": "Waiting for the API key"},
        ),
        # people & access: leads, Managers, the client's Account Manager
        Case("GET", f"{p}/people", inside_project(REPORTERS)),
        # project invitations: leads and Managers (Mayank 25.11.2026)
        Case(
            "POST",
            f"{p}/people/invite",
            inside_project(LEADS),
            {"kind": "team", "name": "New person", "email": "new@matrix.example"},
        ),
        Case("POST", f"{p}/people/{{user_id}}/invite", inside_project(LEADS)),
        Case("DELETE", f"{p}/people/{{user_id}}/invite", inside_project(LEADS)),
        Case("DELETE", f"{p}/people/{{user_id}}", inside_project(LEADS)),
        # status board (BE-03): Managers, the client's Account Manager and the lead PM read it;
        # only the PM who leads the project edits it (not the Manager)
        Case("GET", f"{p}/client-status", inside_project({"manager", "am_own", "pm_lead"})),
        # Project Health report of one project (CR 5): same readers as the status board
        Case("GET", f"{p}/health-report", inside_project({"manager", "am_own", "pm_lead"})),
        Case("GET", f"{p}/health-report/pdf", inside_project({"manager", "am_own", "pm_lead"})),
        Case(
            "PUT",
            f"{p}/client-status",
            inside_project({"pm_lead"}),
            {"version": 0, "client_status": "happy"},
        ),
        Case("GET", f"{p}/team-blocker", inside_project({"manager", "am_own", "pm_lead"})),
        Case(
            "PATCH",
            f"{p}/team-blocker",
            inside_project({"pm_lead"}),
            {"version": 0, "blocker_status": "blocker"},
        ),
        # attention items (BE-04): same readers and editor as the status board
        Case("GET", f"{p}/attention-items", inside_project({"manager", "am_own", "pm_lead"})),
        Case(
            "POST",
            f"{p}/attention-items",
            inside_project({"pm_lead"}),
            {"text": "Need a decision on the budget", "type": "decision"},
        ),
        Case(
            "GET",
            f"{p}/attention-items/{{attention_id}}",
            inside_project({"manager", "am_own", "pm_lead"}),
        ),
        Case(
            "PATCH",
            f"{p}/attention-items/{{attention_id}}",
            inside_project({"pm_lead"}),
            {"version": 1, "state": "communicated"},
        ),
        Case(
            "POST",
            f"{p}/attention-items/{{attention_id}}/resolve",
            inside_project({"pm_lead"}),
            {"version": 1},
        ),
        Case("DELETE", f"{p}/attention-items/{{attention_id}}", inside_project({"pm_lead"})),
        Case(
            "GET",
            f"{p}/attention-items/{{attention_id}}/history",
            inside_project({"manager", "am_own", "pm_lead"}),
        ),
        # generated reports: people who write status reports
        Case("GET", f"{p}/reports", inside_project(REPORTERS)),
        Case(
            "POST",
            f"{p}/reports",
            inside_project(REPORTERS),
            {"kind": "project_status", "period_kind": "overall"},
        ),
        Case("GET", f"{p}/reports/options", inside_project(REPORTERS)),
        Case("GET", f"{p}/reports/{{generated_report_id}}", inside_project(REPORTERS)),
        Case(
            "PUT",
            f"{p}/reports/{{generated_report_id}}",
            inside_project(REPORTERS),
            {"version": 999, "kind": "project_status"},
        ),
        Case(
            "POST",
            f"{p}/reports/{{generated_report_id}}/share",
            inside_project(REPORTERS),
            {"version": 999, "audiences": []},
        ),
        Case("GET", f"{p}/reports/{{generated_report_id}}/pdf", inside_project(REPORTERS)),
        Case("GET", f"{p}/reports/{{generated_report_id}}/pages", inside_project(REPORTERS)),
        Case(
            "POST",
            f"{p}/reports/{{generated_report_id}}/review",
            inside_project(REPORTERS),
            {"version": 999},
        ),
        Case("DELETE", f"{p}/reports/{{generated_report_id}}", inside_project(REPORTERS)),
        # risks, issues, decisions: readers read; leads write
        *[
            case
            for path, key in (
                ("risks", "risk_id"),
                ("issues", "issue_id"),
                ("decisions", "decision_id"),
            )
            for case in (
                Case("GET", f"{p}/{path}", inside_project(READERS)),
                Case("POST", f"{p}/{path}", inside_project(LEADS), {"title": "x"}),
                Case("GET", f"{p}/{path}/{{{key}}}", inside_project(READERS)),
                Case("PATCH", f"{p}/{path}/{{{key}}}", inside_project(LEADS), {"version": 999}),
                Case("DELETE", f"{p}/{path}/{{{key}}}", inside_project(LEADS)),
            )
        ],
        # picklists: staff read; the administrator changes the editable ones
        Case("GET", "/picklists", everywhere(set(ACTORS) - {"client"})),
        Case(
            "POST", "/admin/picklists/{picklist_key}/values", everywhere({"admin"}), {"value": "x"}
        ),
        Case(
            "PATCH",
            "/admin/picklists/{picklist_key}/values/{picklist_value_id}",
            everywhere({"admin"}),
            {"version": 999},
        ),
        # oversight
        Case("GET", "/portfolio", everywhere({"manager"} | ACCOUNT_MANAGERS)),
        # Portfolio overview (BE-01): Managers, PMs and Account Managers; rows follow their
        # overview projects (Manager all, Account Manager their clients', PM the ones they lead)
        Case("GET", "/portfolio-health/roadmap", everywhere(OVERVIEW)),
        # one row of it, opened (Phase 5): only the projects of their own roadmap
        Case(
            "GET",
            "/portfolio-health/roadmap/{project_id}",
            {
                actor: "ok"
                if actor in {"manager", "pm_lead", "am_own"}
                else "404"
                if actor in OVERVIEW
                else "403"
                for actor in ACTORS
            },
        ),
        # the tasks drawn on the roadmap when a week or own dates are chosen: same access and rows
        Case("GET", "/weekly-view", everywhere(OVERVIEW)),
        Case("GET", "/portfolio-health", everywhere(OVERVIEW)),  # BE-06 overview + health
        Case("GET", "/portfolio-health/blocked-tasks", everywhere(OVERVIEW)),
        Case("GET", "/portfolio-health/pdf", everywhere(OVERVIEW)),  # BE-08
        # all change requests (Rina 09.12): same access and rows
        Case("GET", "/change-requests", everywhere(OVERVIEW)),
        Case("GET", "/manager/dashboard", everywhere({"manager"} | ACCOUNT_MANAGERS)),
        # team: Managers see workload and capacity; Admins and Managers set schedules
        Case("GET", "/manager/workload", everywhere({"manager"})),
        Case("GET", "/manager/capacity", everywhere({"manager"})),
        Case("GET", "/manager/schedule", everywhere({"manager", "admin"})),
        Case(
            "PUT",
            "/manager/schedule",
            everywhere({"manager", "admin"}),
            {"weekly_hours": 40, "working_days": [1, 2, 3, 4, 5]},
        ),
        Case("GET", "/manager/people/{user_id}/schedule", everywhere({"manager", "admin"})),
        Case(
            "PUT",
            "/manager/people/{user_id}/schedule",
            everywhere({"manager", "admin"}),
            {"weekly_hours": 20, "working_days": [1, 2, 3]},
        ),
        Case("DELETE", "/manager/people/{user_id}/schedule", everywhere({"manager", "admin"})),
        # reservations: the project's leads and Managers
        Case("GET", f"{p}/reservations", inside_project(LEADS)),
        Case(
            "POST",
            f"{p}/reservations",
            inside_project(LEADS),
            {
                "user_id": v.get("dev_member", ""),
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
                "hours_per_week": 20,
            },
        ),
        Case(
            "PATCH",
            f"{p}/reservations/{{reservation_id}}",
            inside_project(LEADS),
            {"version": 999},
        ),
        Case("DELETE", f"{p}/reservations/{{reservation_id}}", inside_project(LEADS)),
        Case("GET", "/access-overview", everywhere({"manager", "admin"})),
        Case("GET", "/access-overview/export", everywhere({"manager", "admin"})),
        # status reports
        Case("GET", f"{p}/status-reports", inside_project(READERS)),
        Case(
            "POST", f"{p}/status-reports", inside_project(REPORTERS), {"rag": "red", "summary": "x"}
        ),
        Case("GET", f"{p}/status-reports/{{report_id}}", inside_project(READERS)),
        Case("GET", f"{p}/status-reports/{{report_id}}/pdf", inside_project(READERS)),
        Case(
            "PATCH",
            f"{p}/status-reports/{{draft_id}}",
            inside_project(REPORTERS),
            {"version": 999, "rag": "red"},
        ),
        Case("POST", f"{p}/status-reports/{{draft_id}}/publish", inside_project(REPORTERS)),
        Case("DELETE", f"{p}/status-reports/{{draft_id}}", inside_project(REPORTERS)),
        # stakeholders
        Case("GET", f"{p}/stakeholders", inside_project(REPORTERS)),
        Case("POST", f"{p}/stakeholders", inside_project(REPORTERS), {"name": "x"}),
        Case(
            "PATCH",
            f"{p}/stakeholders/{{stakeholder_id}}",
            inside_project(REPORTERS),
            {"version": 999, "name": "x"},
        ),
        Case("DELETE", f"{p}/stakeholders/{{stakeholder_id}}", inside_project(REPORTERS)),
        # money
        Case("GET", f"{p}/finance", inside_project(MONEY)),
        Case(
            "PUT",
            f"{p}/finance/budget",
            inside_project(MONEY),
            {"version": 999, "amount": "1"},
        ),
        Case("GET", f"{p}/finance/entries", inside_project(MONEY)),
        Case("POST", f"{p}/finance/entries", inside_project(MONEY), entry),
        Case("DELETE", f"{p}/finance/entries/{{entry_id}}", inside_project(MONEY)),
        # Pre-Projects and the Project Offer: 403 for everything outside the user's access
        Case("GET", pp, everywhere(PRE_PROJECT_TAB)),
        Case("POST", f"{pp}/from-offer", everywhere(OFFER_ADDERS), files=offer_pdf),
        Case("GET", f"{pp}/waiting-offers", everywhere(PRE_PROJECT_TAB)),
        Case("GET", f"{pp}/options", everywhere(PRE_PROJECT_TAB)),
        Case("POST", pp, everywhere({"manager"}), {"client_name": "Another"}),
        Case("GET", record, everywhere(PRE_PROJECT_READERS)),
        Case(
            "PATCH",
            record,
            everywhere({"manager"}),
            {"version": 999, "project_manager_id": None},
        ),
        Case("GET", f"{record}/documents", everywhere(PRE_PROJECT_DOCUMENT_READERS)),
        Case(
            "POST",
            f"{record}/documents",
            everywhere(PRE_PROJECT_EDITORS),
            files={"file": ("a.txt", b"hello", "text/plain")},
        ),
        # the stored file is not on disk in the matrix (FILE_MISSING counts as passed)
        Case(
            "GET",
            f"{record}/documents/{{document_id}}/file",
            everywhere(PRE_PROJECT_DOCUMENT_READERS),
        ),
        Case("GET", f"{record}/offer", everywhere(PRE_PROJECT_READERS)),
        Case("PUT", f"{record}/offer", everywhere(OFFER_ADDERS), {"form": plan}),
        Case("PATCH", f"{record}/offer", everywhere(OFFER_ADDERS), step),
        Case("POST", f"{record}/offer/read-file", everywhere(OFFER_ADDERS), files=docx),
        Case("POST", f"{record}/offer/from-file", everywhere(OFFER_ADDERS), files=offer_pdf),
        Case(
            "POST",
            f"{record}/offer/upload",
            everywhere(OFFER_ADDERS),
            files=docx,
            data={"form": json.dumps(plan)},
        ),
        Case("POST", f"{record}/offer/send", everywhere(OFFER_ADDERS), step),
        Case("POST", f"{record}/offer/accept", everywhere({"pm_lead"}), step),
        Case(
            "GET",
            "/offers/{offer_id}/versions/{file_number}/file",
            everywhere(PRE_PROJECT_READERS),
        ),
        Case(
            "GET",
            "/offers/{offer_id}/versions/{pdf_number}/pdf",
            everywhere(PRE_PROJECT_READERS),
        ),
        Case("GET", f"{p}/offer", everywhere(OFFER_ON_PROJECT)),
        Case("PUT", f"{p}/offer", everywhere(PROJECT_OFFER_ADDERS), {"form": project_plan}),
        Case("POST", f"{p}/offer/read-file", everywhere(PROJECT_OFFER_ADDERS), files=docx),
        Case(
            "POST",
            f"{p}/offer/upload",
            everywhere(PROJECT_OFFER_ADDERS),
            files=docx,
            data={"form": json.dumps(project_plan)},
        ),
    ]


@pytest.fixture(autouse=True)
def upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))

    async def not_read(*_: Any) -> None:
        """The matrix is about who may upload an offer, not about reading it."""

    monkeypatch.setattr("app.preprojects.offer_reading.read_in_background", not_read)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class Holder:
    """The session of the request being made: a new one for each request."""

    session: AsyncSession


def _app(holder: Holder) -> Any:
    application = create_app()

    async def override_session() -> AsyncIterator[AsyncSession]:
        yield holder.session

    application.dependency_overrides[get_session] = override_session
    application.dependency_overrides[get_settings] = lambda: Settings(
        auth_mode="dev", environment="test"
    )
    return application


def _session_on(connection: AsyncConnection) -> AsyncSession:
    return AsyncSession(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )


async def _build_world(connection: AsyncConnection) -> tuple[dict[str, uuid.UUID], dict[str, str]]:
    ids: dict[str, uuid.UUID] = {}
    async with _session_on(connection) as s:
        for name, role in ACTORS.items():
            user = User(name=name, email=f"{name}@matrix.example", global_role=role.value)
            s.add(user)
            await s.flush()
            ids[name] = user.id
        org = Organisation(name="Matrix client", type="client")
        s.add(org)
        await s.flush()
        s.add(OrganisationAccountManager(organisation_id=org.id, user_id=ids["am_own"]))
        client = await s.get(User, ids["client"])
        assert client is not None
        client.organisation_id = org.id  # the client contact of the organisation
        project = Project(
            code="MTX",
            name="Matrix",
            created_by=ids["pm_lead"],
            client_organisation_id=org.id,
            project_type="external",
        )
        s.add(project)
        await s.flush()
        rows = await statuses.create_defaults(s, project.id)
        s.add(ProjectClientContact(project_id=project.id, user_id=ids["client"]))
        for name, role in (
            ("pm_lead", "project_lead"),
            ("pm_member", "developer"),
            ("dev_lead", "project_lead"),
            ("dev_member", "developer"),
            ("dev_other", "developer"),
        ):
            s.add(ProjectMember(project_id=project.id, user_id=ids[name], project_role=role))
        task = Task(
            project_id=project.id,
            key="MTX-1",
            title="Matrix task",
            status_id=rows[1].id,
            created_by=ids["pm_lead"],
            assignee_id=ids["dev_member"],
        )
        s.add(task)
        await s.flush()
        comment = TaskComment(task_id=task.id, author_id=ids["dev_member"], body="Hello")
        report = StatusReport(
            project_id=project.id,
            rag="green",
            summary="Published",
            report_date=date(2026, 11, 1),
            state="published",
            published_at=datetime(2026, 11, 1, tzinfo=UTC),
            created_by=ids["pm_lead"],
        )
        draft = StatusReport(
            project_id=project.id,
            rag="green",
            summary="Draft",
            report_date=date(2026, 11, 2),
            created_by=ids["pm_lead"],
        )
        stakeholder = Stakeholder(project_id=project.id, name="Sam", created_by=ids["pm_lead"])
        budget = ProjectBudget(project_id=project.id, amount=100, currency="EUR")
        entry = FinanceEntry(
            project_id=project.id,
            kind="spend",
            amount=1,
            entry_date=date(2026, 11, 1),
            description="x",
            created_by=ids["manager"],
        )
        phase = ProjectPhase(
            project_id=project.id,
            name="Design",
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 10),
            position=1,
            client_visible=True,
            created_by=ids["pm_lead"],
        )
        s.add_all([comment, report, draft, stakeholder, budget, entry, phase])
        await s.flush()
        milestone = Milestone(
            project_id=project.id,
            phase_id=phase.id,
            code="M-01",
            name="Design approved",
            due_date=date(2026, 11, 10),
            client_visible=True,
            created_by=ids["pm_lead"],
        )
        s.add(milestone)
        await s.flush()
        change_request = ChangeRequest(
            project_id=project.id,
            code="CR-01",
            title="Move review",
            description="Please move it",
            milestone_id=milestone.id,
            requested_date=date(2026, 11, 20),
            submitted_by=ids["client"],
        )
        s.add(change_request)
        requirement = Requirement(
            project_id=project.id,
            code="REQ-01",
            title="Login page",
            status="awaiting_acceptance",
            created_by=ids["pm_lead"],
        )
        s.add(requirement)
        await s.flush()
        s.add(
            RequirementVersion(
                requirement_id=requirement.id,
                number=1,
                description="Sign in with email",
                acceptance_criteria=["Wrong password shows an error"],
                created_by=ids["pm_lead"],
                published_at=datetime.now(UTC),
                published_by=ids["pm_lead"],
            )
        )
        reservation = Reservation(
            user_id=ids["dev_member"],
            project_id=project.id,
            start_date=date(2026, 11, 1),
            end_date=date(2026, 12, 31),
            hours_per_week=34,
            created_by=ids["pm_lead"],
        )
        s.add(reservation)
        second = Task(
            project_id=project.id,
            key="MTX-2",
            title="Second task",
            status_id=rows[1].id,
            created_by=ids["pm_lead"],
        )
        s.add(second)
        await s.flush()
        link = TaskLink(
            project_id=project.id,
            source_task_id=task.id,
            target_task_id=second.id,
            link_type="relates_to",
            created_by=ids["pm_lead"],
        )
        registers = {
            kind: RegisterItem(
                project_id=project.id,
                kind=kind,
                code=code,
                title=kind,
                status=status,
                created_by=ids["pm_lead"],
            )
            for kind, code, status in (
                ("risk", "R-01", "open"),
                ("issue", "I-01", "open"),
                ("decision", "D-01", "proposed"),
            )
        }
        choice = PicklistValue(
            list_key="project_category", value="Website", position=1, created_by=ids["admin"]
        )
        attention = AttentionItem(
            project_id=project.id,
            text="Approve budget",
            item_type="decision",
            created_by=ids["pm_lead"],
        )
        s.add_all([link, choice, attention, *registers.values()])
        sprint = Sprint(
            project_id=project.id, number=1, name="MTX Sprint 1", created_by=ids["pm_lead"]
        )
        s.add(sprint)
        generated = ProjectReport(
            project_id=project.id,
            kind="project_status",
            title="Project status report",
            period_kind="overall",
            generated_at=datetime.now(UTC),
            prepared_by=ids["pm_lead"],
            shared_with=["account_manager", "client"],
        )
        own_report = ProjectReport(
            project_id=project.id,
            kind="project_status",
            title="Client report",
            period_kind="overall",
            generated_at=datetime.now(UTC),
            prepared_by=ids["client"],
            from_client=True,
        )
        s.add_all([generated, own_report])
        pre_project = PreProject(
            code="PP-0001",
            client_name="Matrix client",
            account_manager_id=ids["am_own"],
            project_manager_id=ids["pm_lead"],
            status="New",
            created_by=ids["manager"],
        )
        s.add(pre_project)
        await s.flush()
        document = PreProjectDocument(
            pre_project_id=pre_project.id,
            file_name="brief.txt",
            storage_key="matrix-missing-file",
            content_type="text/plain",
            size_bytes=5,
            uploaded_by=ids["manager"],
        )
        s.add(document)
        shared = {
            role: ProjectDocument(
                project_id=project.id,
                file_name="shared.txt",
                storage_key="matrix-missing-file",
                content_type="text/plain",
                size_bytes=5,
                uploaded_by=ids[actor],
                uploader_role=role,
            )
            for role, actor in (("pm", "pm_lead"), ("client", "client"))
        }
        s.add_all(shared.values())
        await s.flush()
        await s.commit()
        ids |= {
            "project_id": project.id,
            "task_id": task.id,
            "comment_id": comment.id,
            "report_id": report.id,
            "draft_id": draft.id,
            "stakeholder_id": stakeholder.id,
            "entry_id": entry.id,
            "phase_id": phase.id,
            "milestone_id": milestone.id,
            "request_id": change_request.id,
            "requirement_id": requirement.id,
            "reservation_id": reservation.id,
            "sprint_id": sprint.id,
            "generated_report_id": generated.id,
            "own_report_id": own_report.id,
            "record_id": pre_project.id,
            "document_id": document.id,
            "pm_document_id": shared["pm"].id,
            "client_document_id": shared["client"].id,
            "second_task_id": second.id,
            "link_id": link.id,
            "risk_id": registers["risk"].id,
            "issue_id": registers["issue"].id,
            "decision_id": registers["decision"].id,
            "attention_id": attention.id,
            "picklist_value_id": choice.id,
            "organisation_id": org.id,
            "status_id": rows[1].id,
            "user_id": ids["dev_other"],
            "member_id": ids["client"],
        }
        values = {name: str(value) for name, value in ids.items()}
        values["status_order"] = ",".join(str(r.id) for r in rows)
        values["move_to"] = str(rows[2].id)
        values["picklist_key"] = "project_category"
        values["policy_role"] = "pm"
        values["policy_permission"] = "create_projects"
        values["policy_control"] = "create_tasks"
        values["policy_section"] = "tasks_and_board"
    return ids, values


@pytest_asyncio.fixture
async def world(session: AsyncSession, test_db_url: str) -> AsyncIterator[World]:
    """`session` empties the tables. The world is rolled back with the outer transaction."""
    engine = create_async_engine(test_db_url, poolclass=NullPool)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        ids, values = await _build_world(connection)
        yield World(connection, ids, values)
        await transaction.rollback()
    await engine.dispose()


def _classify(response: httpx.Response) -> str:
    code = response.status_code
    if code in (401, 403):
        return str(code)
    if code == 404 and response.json().get("error", {}).get("message") == "Project not found.":
        return "404"
    if code == 404 and response.json().get("error", {}).get("code") == "FILE_MISSING":
        return "ok"  # past every check; the matrix has no file on disk
    if code == 503 and response.json().get("error", {}).get("code") == "AI_NOT_CONFIGURED":
        return "ok"  # past every check; tests have no AI provider
    if code < 300 or code == 409:  # 409: past the checks, stopped by the stale version or a rule
        return "ok"
    return f"unexpected {code}: {response.text[:120]}"


def _api_routes() -> set[tuple[str, str]]:
    # Read from the OpenAPI schema: FastAPI 0.16x nests included routers, so app.routes is no
    # longer flat. No API route sets include_in_schema=False, so the schema lists them all.
    paths: dict[str, dict[str, Any]] = create_app().openapi()["paths"]
    return {
        (method.upper(), path.removeprefix(API))
        for path, operations in paths.items()
        if path.startswith(API)
        for method in operations
    }


def _route_of(path: str) -> str:
    return (
        path.replace("{draft_id}", "{report_id}")
        .replace("{pm_document_id}", "{document_id}")
        .replace("{client_document_id}", "{document_id}")
        .replace("{generated_report_id}", "{report_id}")
        .replace("{own_report_id}", "{report_id}")
        .replace("{member_id}", "{user_id}")
        .replace("{cr_attachment_id}", "{attachment_id}")
        .replace("{risk_id}", "{item_id}")
        .replace("{issue_id}", "{item_id}")
        .replace("{decision_id}", "{item_id}")
        .replace("{attention_id}", "{item_id}")
        .replace("{picklist_key}", "{key}")
        .replace("{policy_role}", "{role}")
        .replace("{policy_permission}", "{permission}")
        .replace("{policy_control}", "{permission}")
        .replace("{policy_section}", "{section}")
        .replace("{picklist_value_id}", "{value_id}")
        .replace("{file_number}", "{number}")
        .replace("{pdf_number}", "{number}")
    )


def test_a_rule_exists_for_every_route(world_paths: set[tuple[str, str]]) -> None:
    missing = _api_routes() - world_paths - NO_ROLE_RULE
    assert not missing, f"routes without a permission rule: {sorted(missing)}"
    stale = world_paths - _api_routes()
    assert not stale, f"rules for routes that no longer exist: {sorted(stale)}"


@pytest.fixture
def world_paths() -> set[tuple[str, str]]:
    names = (
        "dev_out",
        "dev_other",
        "am_own",
        "client",
        "policy_role",
        "policy_permission",
        "policy_control",
        "policy_section",
        "status_id",
        "status_order",
        "move_to",
        "phase_id",
        "task_id",
        "sprint_id",
        "second_task_id",
    )
    empty = World(None, {}, dict.fromkeys(names, ""))  # type: ignore[arg-type]
    return {(c.method, _route_of(c.path)) for c in cases(empty)}


# One test per kind of user (and anonymous), so pytest-xdist can spread the matrix over workers.
@pytest.mark.parametrize("actor", [*ACTORS, "anonymous"])
async def test_every_kind_of_user_gets_the_expected_answer_on_every_route(
    world: World, actor: str
) -> None:
    holder = Holder()
    transport = httpx.ASGITransport(app=_app(holder), raise_app_exceptions=False)
    wrong: list[str] = []
    async with httpx.AsyncClient(transport=transport, base_url="http://matrix") as http:

        async def call(case: Case, actor: str | None) -> str:
            nested = await world.connection.begin_nested()
            holder.session = _session_on(world.connection)
            path = API + case.path.format(**world.values)
            headers = {HEADER: world.values[actor]} if actor else {}
            try:
                if case.files:
                    response = await http.request(
                        case.method,
                        path,
                        headers=headers,
                        files=case.files,
                        data=case.data,
                        params=case.params,
                    )
                else:
                    response = await http.request(
                        case.method, path, headers=headers, json=case.body, params=case.params
                    )
            finally:
                await holder.session.close()
                await nested.rollback()
            return _classify(response)

        # The file of the download rule: made through the API and kept for every later request.
        holder.session = _session_on(world.connection)
        uploaded = await http.post(
            f"{API}/tasks/{world.values['task_id']}/attachments",
            headers={HEADER: world.values["dev_member"]},
            files={"file": ("a.txt", b"hello", "text/plain")},
        )
        await holder.session.close()
        assert uploaded.status_code == 201, uploaded.text
        world.values["attachment_id"] = uploaded.json()["id"]
        holder.session = _session_on(world.connection)
        cr_file = await http.post(
            f"{API}/projects/{world.values['project_id']}/change-requests/"
            f"{world.values['request_id']}/attachments",
            headers={HEADER: world.values["pm_lead"]},
            files={"file": ("cr.txt", b"hello", "text/plain")},
        )
        await holder.session.close()
        assert cr_file.status_code == 201, cr_file.text
        world.values["cr_attachment_id"] = cr_file.json()["id"]
        # An offer with a file (version 1) and one made with the form (version 2), sent to the PM.
        record = f"{API}/pre-projects/{world.values['record_id']}/offer"
        plan = next(c.body for c in cases(world) if c.method == "PUT" and c.path.endswith("/offer"))
        assert plan is not None

        async def offer_step(method: str, tail: str, actor: str, **kwargs: Any) -> dict[str, Any]:
            holder.session = _session_on(world.connection)
            headers = {HEADER: world.values[actor]}
            response = await http.request(method, record + tail, headers=headers, **kwargs)
            await holder.session.close()
            assert response.status_code in (200, 201), response.text
            return response.json()["offer"]

        offer = await offer_step(
            "POST",
            "/upload",
            "am_own",
            files={"file": ("offer.docx", _docx(), "application/octet-stream")},
            data={"form": json.dumps(plan["form"])},
        )
        offer = await offer_step("POST", "/send", "am_own", json={"version": offer["version"]})
        # Only an offer from before the lock takes a second version.
        await world.connection.execute(
            text("UPDATE project_offers SET status = 'incomplete', version = version + 1")
        )
        offer["version"] += 1
        offer = await offer_step("PUT", "", "am_own", json=plan | {"version": offer["version"]})
        await offer_step("POST", "/send", "am_own", json={"version": offer["version"]})
        world.values["offer_id"] = offer["id"]
        world.values["file_number"] = "1"
        world.values["pdf_number"] = "2"

        for case in cases(world):
            expected = "401" if actor == "anonymous" else case.expected[actor]
            actual = await call(case, None if actor == "anonymous" else actor)
            if actual != expected:
                wrong.append(f"{case.method} {case.path} as {actor}: {actual}, not {expected}")

    assert not wrong, "\n" + "\n".join(wrong)
