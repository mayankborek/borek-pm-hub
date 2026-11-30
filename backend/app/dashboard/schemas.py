"""Response shapes for the PM and developer dashboards (F06, F07)."""

import uuid
from datetime import date

from pydantic import BaseModel, Field

from app.common.enums import StatusCategory
from app.projects.schemas import TaskSummary
from app.tasks.schemas import TaskOut, UserBrief


class MemberCounts(BaseModel):
    user: UserBrief
    project_role: str
    tasks: TaskSummary = Field(description="Tasks assigned to this member in the project.")


class ProjectCard(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    status: str
    start_date: date | None
    target_end_date: date | None
    tasks: TaskSummary
    members: list[MemberCounts] = Field(
        default_factory=list, description="Per-member counts; only filled on the developer view."
    )


class AttentionList(BaseModel):
    """The first `limit` tasks that need action; `total` is the full count."""

    total: int
    items: list[TaskOut]


class StatusCategoryCount(BaseModel):
    category: StatusCategory
    count: int


class PmDashboard(BaseModel):
    """All active projects. Archived projects and tasks are not counted."""

    active_projects: int = Field(description="Projects with status 'active'.")
    projects_total: int = Field(description="Non-archived projects, any status.")
    summary: TaskSummary
    status_breakdown: list[StatusCategoryCount] = Field(
        description="Tasks per status category over the same projects as `summary` (open and "
        "done). Always every category, in workflow order: backlog, todo, in_progress, blocked, "
        "done; the counts add up to `summary.total`."
    )
    projects: list[ProjectCard]
    blocked: AttentionList = Field(description="Longest without an update first.")
    overdue: AttentionList = Field(description="Oldest due date first.")


class MyDashboard(BaseModel):
    """The signed-in user's tasks and projects (developer landing data)."""

    summary: TaskSummary = Field(description="Tasks assigned to me.")
    due_this_week: int = Field(
        description="My open tasks due from today through Sunday of this week (ISO week)."
    )
    due_today: int = Field(description="My open tasks due today (part of `due_this_week`).")
    projects: list[ProjectCard] = Field(description="My projects, with per-member counts.")
    focus: AttentionList = Field(
        description="My Focus: my open tasks, in progress first, then blocked, to do and "
        "backlog; within that by priority (highest first), then due date (none last)."
    )
    blocked: AttentionList
    overdue: AttentionList
