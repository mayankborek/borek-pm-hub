"""Request and response shapes for the status and task endpoints."""

import uuid
from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.common.enums import BlockedCategory, EstimateUnit, StatusCategory, TaskPriority
from app.common.validation import check_date, clean_optional_text, clean_text
from app.manager.schemas import NextMilestone
from app.sprints.schemas import SprintBrief

MAX_LABELS = 10
MAX_LABEL_INPUT = 50  # raw list size accepted before de-duplication
MAX_DESCRIPTION = 20_000
MAX_BLOCKED_REASON = 1_000
BLOCKED_CATEGORY_HELP = (
    "Why a blocked task waits: waiting_on_client, no_resource, access_or_dependency, other. "
    "Only used while the status is blocked; left out or null keeps the current one (`other` "
    "when the task becomes blocked without one). Cleared when the task is unblocked."
)
# About a month of work (160 hours) or a quarter (12 weeks); bigger work is split into tasks.
MAX_ESTIMATE_BY_UNIT = {
    EstimateUnit.MINUTES: 4_800,
    EstimateUnit.HOURS: 160,
    EstimateUnit.WEEKS: 12,
}
MAX_ESTIMATE = max(MAX_ESTIMATE_BY_UNIT.values())


# --- statuses ---------------------------------------------------------------------------------


def _clean_name(value: str) -> str:
    return clean_text(value, label="Name")


class StatusCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=50)
    category: StatusCategory

    _strip = field_validator("name")(_clean_name)


class StatusUpdate(BaseModel):
    """PATCH body: send only what changes."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=50)
    category: StatusCategory | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        return None if value is None else _clean_name(value)


class StatusOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status_ids: list[uuid.UUID] = Field(description="Every status of the project, in new order.")


class StatusBrief(BaseModel):
    id: uuid.UUID
    name: str
    category: StatusCategory


class LabelOut(BaseModel):
    name: str = Field(description="Exact spelling, as stored on the tasks.")
    task_count: int = Field(description="Active tasks in the project with this label.")


class StatusOut(StatusBrief):
    position: int
    task_count: int = Field(description="Tasks in this status, archived ones excluded.")
    archived_task_count: int = Field(
        description=(
            "Archived tasks in this status. Deleting the status needs `move_to` when "
            "task_count + archived_task_count > 0."
        )
    )


# --- tasks ------------------------------------------------------------------------------------


def _clean_labels(values: list[str]) -> list[str]:
    if len(values) > MAX_LABEL_INPUT:
        raise ValueError(f"A task can have at most {MAX_LABELS} labels.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values:
        label = clean_text(value, label="A label") if value.strip() else ""
        if not label:
            raise ValueError("Labels must not be empty.")
        if len(label) > 30:
            raise ValueError("A label can have at most 30 characters.")
        if label.lower() not in seen:
            seen.add(label.lower())
            cleaned.append(label)
    if len(cleaned) > MAX_LABELS:
        raise ValueError(f"A task can have at most {MAX_LABELS} labels.")
    return cleaned


def _clean_title(value: str) -> str:
    return clean_text(value, label="Title")


def _clean_description(value: str | None) -> str | None:
    return clean_optional_text(value, max_length=MAX_DESCRIPTION, label="Description")


def _clean_reason(value: str | None) -> str | None:
    return clean_optional_text(value, max_length=MAX_BLOCKED_REASON, label="Blocked reason")


def estimate_too_large(value: int | None, unit: str | None) -> str | None:
    """The error message when `value` exceeds the cap of `unit`, else None."""
    if value is None or unit is None:
        return None
    cap = MAX_ESTIMATE_BY_UNIT[EstimateUnit(unit)]
    if value <= cap:
        return None
    return f"estimate_value can be at most {cap} {EstimateUnit(unit).value}."


def _check_estimate(value: int | None, unit: EstimateUnit | None) -> None:
    if (value is None) != (unit is None):
        raise ValueError("estimate_value and estimate_unit must be sent together.")
    message = estimate_too_large(value, unit)
    if message:
        raise ValueError(message)


def _check_start(value: date | None) -> date | None:
    return check_date(value, "start_date")


def _check_due(value: date | None) -> date | None:
    return check_date(value, "due_date")


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    status_id: uuid.UUID | None = Field(
        default=None, description="Defaults to the first 'todo' status of the project."
    )
    priority: TaskPriority = TaskPriority.MEDIUM
    labels: list[str] = Field(default_factory=list)
    start_date: date | None = None
    due_date: date | None = Field(default=None, description="Date the task should be completed.")
    estimate_value: int | None = Field(
        default=None, gt=0, le=MAX_ESTIMATE, description="Whole amount; needs estimate_unit."
    )
    estimate_unit: EstimateUnit | None = Field(
        default=None, description="minutes, hours or weeks; needs estimate_value."
    )
    assignee_id: uuid.UUID | None = Field(
        default=None, description="Developers can only assign tasks to themselves."
    )
    milestone_id: uuid.UUID | None = Field(
        default=None, description="A milestone of the project (project leads only)."
    )
    sprint_id: uuid.UUID | None = Field(
        default=None,
        description="A planned or active sprint of the project (project leads only); else backlog.",
    )
    reporter_id: uuid.UUID | None = Field(
        default=None,
        description="Project leads only: an active project member; left out = the creator.",
    )
    blocked_reason: str | None = None
    blocked_category: BlockedCategory | None = Field(
        default=None, description=BLOCKED_CATEGORY_HELP
    )

    _strip_title = field_validator("title")(_clean_title)
    _clean = field_validator("labels")(_clean_labels)
    _clean_desc = field_validator("description")(_clean_description)
    _clean_blocked = field_validator("blocked_reason")(_clean_reason)
    _range_start = field_validator("start_date")(_check_start)
    _range_due = field_validator("due_date")(_check_due)

    @model_validator(mode="after")
    def _check_dates(self) -> Self:
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValueError("due_date must not be before start_date.")
        _check_estimate(self.estimate_value, self.estimate_unit)
        return self


class TaskUpdate(BaseModel):
    """PATCH body. Send `version` plus only the fields that change.

    PMs may change everything. Developers may change `status_id`, `blocked_reason` and
    `blocked_category` on tasks assigned to them, nothing else.
    """

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1, description="Version from the last read (optimistic locking).")
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    status_id: uuid.UUID | None = None
    priority: TaskPriority | None = None
    labels: list[str] | None = None
    start_date: date | None = None
    due_date: date | None = None
    estimate_value: int | None = Field(default=None, gt=0, le=MAX_ESTIMATE)
    estimate_unit: EstimateUnit | None = None
    assignee_id: uuid.UUID | None = None
    reporter_id: uuid.UUID | None = Field(
        default=None,
        description="Project leads only: an active project member (PM, developer, Manager). "
        "Cannot be null; starts as the task's creator.",
    )
    milestone_id: uuid.UUID | None = Field(
        default=None, description="Project leads only; null removes the link."
    )
    sprint_id: uuid.UUID | None = Field(
        default=None,
        description="Project leads only: a planned or active sprint; null = back to the backlog.",
    )
    blocked_reason: str | None = None
    blocked_category: BlockedCategory | None = Field(
        default=None, description=BLOCKED_CATEGORY_HELP
    )

    @field_validator("title")
    @classmethod
    def _strip_title(cls, value: str | None) -> str | None:
        return None if value is None else _clean_title(value)

    @field_validator("labels")
    @classmethod
    def _clean(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _clean_labels(value)

    @field_validator("title", "priority", "labels", "status_id", "reporter_id", mode="before")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field cannot be empty.")
        return value

    _clean_desc = field_validator("description")(_clean_description)
    _clean_blocked = field_validator("blocked_reason")(_clean_reason)
    _range_start = field_validator("start_date")(_check_start)
    _range_due = field_validator("due_date")(_check_due)

    @model_validator(mode="after")
    def _check_pair(self) -> Self:
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValueError("due_date must not be before start_date.")
        if self.estimate_value is not None and self.estimate_unit is not None:
            _check_estimate(self.estimate_value, self.estimate_unit)
        return self


class AssigneeUpdate(BaseModel):
    """PUT body for assigning a task. `assignee_id: null` unassigns it."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1, description="Version from the last read (optimistic locking).")
    assignee_id: uuid.UUID | None


class UserBrief(BaseModel):
    id: uuid.UUID
    name: str
    email: str


class MilestoneBrief(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    due_date: date


class TaskOut(BaseModel):
    id: uuid.UUID
    key: str
    external_key: str | None = Field(description="Key in the system it was imported from, if any.")
    project_id: uuid.UUID
    project_name: str
    title: str
    description: str | None
    status: StatusBrief
    priority: TaskPriority
    labels: list[str]
    start_date: date | None
    due_date: date | None
    estimate_value: int | None
    estimate_unit: str | None
    assignee: UserBrief | None
    reporter: UserBrief
    milestone_id: uuid.UUID | None = Field(default=None, description="The linked milestone.")
    sprint_id: uuid.UUID | None = Field(
        default=None,
        description="The sprint it is in (a completed one for done tasks); null = backlog.",
    )
    milestone: MilestoneBrief | None = Field(
        default=None, description="Name and date of `milestone_id`; null when there is none."
    )
    sprint: SprintBrief | None = Field(
        default=None, description="Number, name and state of `sprint_id`; null = backlog."
    )
    blocked_reason: str | None
    blocked_category: BlockedCategory | None = Field(
        default=None, description="Why it waits; set while blocked, else null."
    )
    blocked_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    comment_count: int = Field(
        default=0, description="Comments on the task, deleted ones excluded."
    )
    attachment_count: int = Field(
        default=0, description="Files and links on the task, deleted ones excluded."
    )
    version: int


class TaskListOut(BaseModel):
    items: list[TaskOut]
    total: int
    page: int
    page_size: int


class BoardColumn(BaseModel):
    status: StatusOut
    total: int
    tasks: list[TaskOut]


class BoardOut(BaseModel):
    """Kanban data: one column per project status, in the project's order."""

    columns: list[BoardColumn]
    total: int


class ImportIssueOut(BaseModel):
    row: int = Field(description="Spreadsheet row number; the header is row 1.")
    external_key: str | None = Field(description="Issue key in the file, if the row has one.")
    field: str | None = Field(description="Column the problem is about.")
    message: str


class ImportResultOut(BaseModel):
    """What an import did (`dry_run=false`) or would do (`dry_run=true`, nothing is saved)."""

    dry_run: bool
    total_rows: int
    created: int = Field(description="Tasks created, or that would be created in a dry run.")
    skipped_existing: int = Field(description="Rows whose issue key is already in the project.")
    failed: int = Field(description="Rows that cannot become a task (see `failures`).")
    failures: list[ImportIssueOut] = Field(description="At most 200; `failed` is the full count.")
    warnings: list[ImportIssueOut] = Field(description="At most 200; see `warning_count`.")
    warning_count: int
    unknown_statuses: dict[str, str] = Field(
        description="Status names in the file that are not statuses of the project, and the "
        "status they became."
    )
    unknown_assignees: list[str] = Field(description="Names with no matching active user.")
    members_added: list[str] = Field(description="Assignees added to the project as members.")
    ignored_columns: list[str]
    other_projects_in_file: list[str] = Field(
        description="More than one Jira project in the file; all rows go into the chosen one."
    )


TaskSort = Literal[
    "created_at",
    "-created_at",
    "updated_at",
    "-updated_at",
    "due_date",
    "-due_date",
    "priority",
    "-priority",
]


class ReportBlocker(BaseModel):
    """Developer entry point "Report blocker": moves the task to the project's Blocked status
    with the reason in one step. The project leads are notified (task.blocked)."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1, description="Version from the last read (optimistic locking).")
    reason: str = Field(min_length=1, max_length=MAX_BLOCKED_REASON)
    category: BlockedCategory | None = Field(default=None, description=BLOCKED_CATEGORY_HELP)

    @field_validator("reason")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = _clean_reason(value)
        if cleaned is None:
            raise ValueError("Say what blocks the task.")
        return cleaned


class StatusCount(BaseModel):
    status: StatusBrief
    position: int
    count: int


class PriorityCount(BaseModel):
    priority: TaskPriority
    count: int


class TaskStatsOut(BaseModel):
    """Task figures for the project Overview (PM design: KPI cards + status / priority charts).

    Counts active tasks only (archived ones are left out). The status chart's "Done" checkbox
    is a frontend toggle: every status is returned, done ones included."""

    today: date
    total: int = Field(description="Active tasks in the project.")
    open: int = Field(description="Tasks not in a done status.")
    completed: int = Field(description="Tasks in a done status.")
    progress_percent: int | None = Field(
        description="completed / total, rounded down; null when the project has no tasks."
    )
    overall_progress: int | None = Field(
        description="Overall project progress, the shared task-weighted value: completed eligible "
        "milestones reached, or of tasks done when there are no milestones; null = neither."
    )
    due_this_week: int = Field(
        description="Open tasks due from today through Sunday of this week (ISO week)."
    )
    overdue: int = Field(description="Open tasks whose due date is before today.")
    blocked: int = Field(description="Tasks in a blocked status (the 'needs attention' card).")
    team_members: int = Field(description="Active people who are members of the project.")
    team_functions: int = Field(
        description="Different job titles among those members ('Across 3 functions'); people "
        "without a job title are not counted."
    )
    next_milestone: NextMilestone | None = Field(
        description="The open milestone due first (late ones included)."
    )
    by_status: list[StatusCount] = Field(
        description="Every project status in board order, zero counts included."
    )
    by_priority: list[PriorityCount] = Field(description="Highest to lowest, zero counts included.")
