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
