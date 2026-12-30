import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.change_requests.models import ChangeRequestStatus
from app.common.enums import ProjectRole, ProjectStatus, ProjectType, TaskPriority
from app.common.validation import clean_optional_text
from app.milestones.schemas import MilestoneState, PhaseStatus
from app.organisations.schemas import OrganisationBrief, PersonBrief
from app.portfolio_health.models import (
    MAX_BLOCKER_NOTE,
    MAX_CLIENT_REASON,
    BlockerStatus,
    ClientStatus,
)
from app.registers.models import IssueStatus

VERSION_HELP = (
    "The `version` from the last GET. 0 while the board was never saved (the first save "
    "creates it). Another version: 409 VERSION_CONFLICT, reload."
)


class PartStamp(BaseModel):
    """Who saved this part last and when; both null = never saved."""

    updated_at: datetime | None
    updated_by: PersonBrief | None
    stale: bool = Field(
        description="True when this part was never saved or not saved for 14 days or more."
    )


class ClientStatusOut(PartStamp):
    project_id: uuid.UUID
    client_status: ClientStatus
    client_reason: str | None
    version: int = Field(description="Shared by both parts of the board; send it back to save.")
    can_edit: bool = Field(description="True only for a PM who leads this project.")


class ClientStatusUpdate(BaseModel):
    """Replaces the client part: status and reason (blank or null clears the reason)."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=0, description=VERSION_HELP)
    client_status: ClientStatus
    client_reason: str | None = None

    @field_validator("client_reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=MAX_CLIENT_REASON, label="Reason")


class BoardMember(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    project_role: ProjectRole


class TeamBlockerOut(PartStamp):
    project_id: uuid.UUID
    members: list[BoardMember] = Field(description="Project members, by name.")
    no_developer: bool = Field(description="True when no member has the project role developer.")
    blocker_status: BlockerStatus
    blocker_note: str | None
    version: int = Field(description="Shared by both parts of the board; send it back to save.")
    can_edit: bool = Field(description="True only for a PM who leads this project.")


class TeamBlockerUpdate(BaseModel):
    """Send `version` plus the fields that change. Null or blank `blocker_note` clears it."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=0, description=VERSION_HELP)
    blocker_status: BlockerStatus | None = None
    blocker_note: str | None = None

    @field_validator("blocker_note")
    @classmethod
    def _clean_note(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=MAX_BLOCKER_NOTE, label="Note")

    @model_validator(mode="after")
    def _status_not_null(self) -> "TeamBlockerUpdate":
        if "blocker_status" in self.model_fields_set and self.blocker_status is None:
            raise ValueError("blocker_status cannot be null.")
        return self


# --- portfolio roadmap (BE-07) ------------------------------------------------------------------


class MilestoneMarker(StrEnum):
    """The diamond on the portfolio roadmap."""

    REACHED = "reached"  # marked done
    AHEAD = "ahead"  # not done, due date not passed yet
    LATE = "late"  # not done, due date passed


class LanePhase(BaseModel):
    id: uuid.UUID
    name: str
    start_date: date
    end_date: date
    status: PhaseStatus
    is_late: bool
    progress: int | None = Field(
        description="Task-weighted 0-100, as on the project's roadmap: done tasks of the phase's "
        "milestones divided by all of them. Null = no tasks."
    )
    milestones_total: int
    milestones_done: int


class LaneMilestone(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    due_date: date
    phase_id: uuid.UUID | None
    state: MilestoneState = Field(description="Same state as on the project's roadmap.")
    marker: MilestoneMarker
    progress: int | None


class RoadmapSignals(BaseModel):
    """What stands in a project's way, each kind counted on its own (a record counts once).
    A count is null when the reader may not see that kind of record in this project."""

    blockers: int | None = Field(
        description="blocked_tasks + team_issues. Change requests are never part of it: a "
        "pending review or a declined request is not a blocker in itself."
    )
    blocked_tasks: int | None = Field(description="Tasks in a blocked status, not archived.")
    team_issues: int | None = Field(description="Issues of the project not resolved or closed.")
    changes_in_review: int | None = Field(
        description="Change requests not decided yet: pending, in review, waiting for the client."
    )
    changes_declined: int | None
    team_status: BlockerStatus = Field(
        description="The PM's own summary on the status board. Not counted in `blockers`: it "
        "describes the same problems as the tasks and issues."
    )


class RoadmapLane(BaseModel):
    project_id: uuid.UUID
    code: str
    name: str
    status: ProjectStatus
    client_organisation: OrganisationBrief | None
    start_date: date | None
    target_end_date: date | None
    project_type: ProjectType
    progress: int | None = Field(
        description="Overall project progress 0-100: tasks_done / tasks_total, the same shared "
        "rule as everywhere else. Null = no tasks."
    )
    tasks_total: int = Field(description="Every task of the project that is not archived.")
    tasks_done: int = Field(description="Those in a done status.")
    planned_progress: int | None = Field(
        description="Where it should be today: share of the timeline (timeline_start -> "
        "timeline_end) already passed, 0-100. Null without dates. Behind plan when progress is "
        "lower."
    )
    timeline_start: date | None = Field(
        description="Project start date; without one, the first phase or milestone date."
    )
    timeline_end: date | None = Field(
        description="Project target end date; without one, the last phase or milestone date."
    )
    has_dates: bool = Field(
        description="False when the project has no phases and no milestones at all: show "
        '"No dates yet". True but empty lists = nothing inside the window.'
    )
    phases: list[LanePhase] = Field(description="Phases overlapping the window, in order.")
    milestones: list[LaneMilestone] = Field(description="Milestones due in the window.")
    # Independent of the window: the project as it stands today.
    current_phases: list[LanePhase] = Field(
        description="Every phase in progress, in order; several when they run in parallel."
    )
    next_phase: LanePhase | None = Field(description="The first phase not started yet.")
    phases_total: int
    phases_completed: int
    next_milestone: LaneMilestone | None = Field(
        description="The first milestone not reached that is due today or later."
    )
    late_milestones: int = Field(description="Milestones past their due date, not reached.")
    signals: RoadmapSignals


class PortfolioRoadmapOut(BaseModel):
    today: date
    range_start: date
    range_end: date
    projects: list[RoadmapLane] = Field(description="Every visible project, by code.")


class RoadmapMilestone(LaneMilestone):
    """A milestone in the opened row of the roadmap."""

    deliverable: str | None
    original_due_date: date | None = Field(description="Set when the date was moved.")
    phase_name: str | None
    overdue: bool = Field(description="Not reached and past its due date.")
    tasks_total: int
    tasks_done: int
    blocked_tasks: int | None = Field(description="Null when the reader may not see tasks.")
    owner: PersonBrief | None


class RoadmapPhaseDetail(LanePhase):
    tasks_total: int
    tasks_done: int
    milestones: list[RoadmapMilestone] = Field(description="By due date.")


class RoadmapIssue(BaseModel):
    """An issue the team reported (the project's issue register), not resolved or closed."""

    id: uuid.UUID
    code: str
    title: str
    status: IssueStatus
    priority: TaskPriority | None = Field(description="Its severity, when someone set one.")
    owner: PersonBrief | None
    due_date: date | None
    overdue: bool
    created_at: datetime


class RoadmapTeamStatus(BaseModel):
    """The team part of the status board (BE-03)."""

    status: BlockerStatus
    note: str | None
    updated_at: datetime | None
    updated_by: PersonBrief | None


class RoadmapChange(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    status: ChangeRequestStatus
    since: datetime = Field(description="When it got this status.")
    submitted_by: PersonBrief
    decided_by: PersonBrief | None
    decision_note: str | None


class RoadmapDetailOut(BaseModel):
    """One project of the roadmap, opened. A list is null when the reader may not see that
    kind of record in this project."""

    project_id: uuid.UUID
    progress: int | None
    tasks_total: int
    tasks_done: int
    signals: RoadmapSignals
    phases: list[RoadmapPhaseDetail] = Field(description="In order, whatever their dates.")
    unphased_milestones: list[RoadmapMilestone]
    upcoming: list[RoadmapMilestone] = Field(
        description="Every milestone not reached, by due date: overdue ones first, marked."
    )
    blocked_tasks: list["BlockedTaskRow"] | None = Field(
        description="Longest blocked first, at most 100 (`signals.blocked_tasks` has the count)."
    )
    team_issues: list[RoadmapIssue] | None
    team_status: RoadmapTeamStatus
    changes_in_review: list[RoadmapChange] | None = Field(description="Newest first.")
    changes_declined: list[RoadmapChange] | None = Field(description="Newest first.")


# --- portfolio overview (BE-06) -----------------------------------------------------------------


class HealthLevel(StrEnum):
    """The verdict per project, worst first: what management looks at first."""

    NEEDS_INTERVENTION = "needs_intervention"
    NEEDS_ATTENTION = "needs_attention"
    ON_TRACK = "on_track"


class HealthReasonCode(StrEnum):
    # needs intervention
    RAG_RED = "rag_red"  # latest published status report is red
    CLIENT_AT_RISK = "client_at_risk"
    BLOCKER = "blocker"  # team-blocker status "blocker"
    MILESTONE_LATE = "milestone_late"  # due date passed, not reached (detail: codes)
    BEHIND_PLAN = "behind_plan"  # actual progress behind planned (detail: gap in points)
    # needs attention
    RAG_AMBER = "rag_amber"
    BLOCKER_TO_DISCUSS = "blocker_to_discuss"
    NO_DEVELOPER = "no_developer"  # active project without a developer member
    TASKS_PAST_DUE = "tasks_past_due"  # detail: how many
    ATTENTION_ITEMS_OPEN = "attention_items_open"  # detail: how many
    CLIENT_STATUS_STALE = "client_status_stale"  # never saved or 14+ days old
    BLOCKER_STATUS_STALE = "blocker_status_stale"


class HealthReason(BaseModel):
    code: HealthReasonCode
    level: HealthLevel = Field(description="The level this reason alone leads to.")
    detail: str | None = Field(
        default=None,
        description="milestone_late: the late milestone codes (comma separated); behind_plan: "
        "the gap in percentage points; tasks_past_due / attention_items_open: the count.",
    )


class ProjectHealth(BaseModel):
    level: HealthLevel = Field(description="The worst level among the reasons; on_track if none.")
    reasons: list[HealthReason] = Field(description="Worst first. Empty when on track.")


class HealthTasks(BaseModel):
    open: int = Field(description="Not in a done status (same as task-stats).")
    on_hold: int = Field(description="In a blocked status.")
    past_due: int = Field(description="Open with a due date before today.")


class HealthMilestone(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    due_date: date
    state: MilestoneState


class HealthPhase(BaseModel):
    id: uuid.UUID
    name: str
    start_date: date
    end_date: date
    status: PhaseStatus
    progress: int | None = Field(description="Done share 0-100, as on the roadmap.")


class HealthClient(BaseModel):
    status: ClientStatus
    reason: str | None
    updated_at: datetime | None
    updated_by: PersonBrief | None
    stale: bool


class HealthTeam(BaseModel):
    members: list[BoardMember] = Field(description="Project members, by name.")
    no_developer: bool
    blocker_status: BlockerStatus
    blocker_note: str | None
    updated_at: datetime | None
    updated_by: PersonBrief | None
    stale: bool


class ProjectHealthRow(BaseModel):
    project_id: uuid.UUID
    code: str
    name: str
    status: ProjectStatus
    project_type: ProjectType
    client_organisation: OrganisationBrief | None
    leads: list[PersonBrief] = Field(description="Members with the project role project lead.")
    rag: str | None = Field(description="green / amber / red of the latest published report.")
    rag_date: date | None
    progress: int | None = Field(description="Actual progress, as on the portfolio roadmap.")
    planned_progress: int | None = Field(description="Planned progress, as on the roadmap.")
    timeline_start: date | None = Field(description="As on the roadmap lane.")
    timeline_end: date | None = Field(description="As on the roadmap lane.")
    current_phase: HealthPhase | None = Field(
        description="The first phase (in order) that is not completed; null without phases."
    )
    tasks: HealthTasks
    next_milestone: HealthMilestone | None = Field(description="First milestone not reached.")
    late_milestones: int
    client: HealthClient
    team: HealthTeam
    attention_items_open: int = Field(description="Open + communicated attention items.")
    change_requests_waiting: int = Field(
        description="Pending, in review or waiting for the client."
    )
    board_version: int = Field(description="Status board version for saving (0 = never saved).")
    can_edit: bool = Field(description="True only for the PM who leads this project.")
    health: ProjectHealth


class HealthSummary(BaseModel):
    projects: int
    by_health: dict[str, int] = Field(description="Every HealthLevel, zeros included.")
    tasks: HealthTasks
    client_at_risk: int
    blockers: int = Field(description="Projects with blocker status `blocker`.")
    to_discuss: int = Field(description="Projects with blocker status `to_discuss`.")
    no_developer: int = Field(description="Active projects without a developer.")
    stale_boards: int = Field(description="Projects with a stale client or blocker part.")
    late_milestones: int
    attention_items_open: int
    change_requests_waiting: int


class PortfolioHealthOut(BaseModel):
    today: date
    summary: HealthSummary
    projects: list[ProjectHealthRow] = Field(
        description="Worst first (needs intervention, then attention, then on track; more "
        "reasons first), then by code. Completed projects last, without reasons."
    )


class ProjectBrief(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class BlockedTaskRow(BaseModel):
    id: uuid.UUID
    key: str
    title: str
    project: ProjectBrief
    status: str = Field(description="The task's status name.")
    blocked_category: str | None
    blocked_reason: str | None
    blocked_at: datetime | None
    assignee: PersonBrief | None
    due_date: date | None


class BlockedTasksOut(BaseModel):
    items: list[BlockedTaskRow] = Field(description="Longest blocked first.")
    total: int
    page: int
    page_size: int
    by_category: dict[str, int] = Field(
        description="Every blocked category (null counted as other), before paging."
    )


RoadmapDetailOut.model_rebuild()
