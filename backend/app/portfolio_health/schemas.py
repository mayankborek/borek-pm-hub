import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.common.enums import ProjectRole, ProjectStatus, ProjectType
from app.common.validation import clean_optional_text
from app.milestones.schemas import MilestoneState, PhaseStatus
from app.organisations.schemas import OrganisationBrief, PersonBrief
from app.portfolio_health.models import (
    MAX_BLOCKER_NOTE,
    MAX_CLIENT_REASON,
    BlockerStatus,
    ClientStatus,
)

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
        description="Done share 0-100, as on the project's roadmap: done tasks of the phase's "
        "milestones (without linked tasks: share of done milestones). Null = unknown."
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
        description="Actual progress 0-100: the average of its milestones' progress (done = 100, "
        "else share of done tasks, no tasks = 0). Null = no milestones."
    )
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


class PortfolioRoadmapOut(BaseModel):
    today: date
    range_start: date
    range_end: date
    projects: list[RoadmapLane] = Field(description="Every visible project, by code.")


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
