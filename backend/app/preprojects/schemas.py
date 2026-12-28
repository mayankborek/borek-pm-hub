import uuid
from collections.abc import Callable
from datetime import date, datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.common.validation import check_date, clean_optional_text, clean_text
from app.organisations.schemas import PersonBrief
from app.preprojects.models import OfferSource, OfferStatus
from app.projects.schemas import clean_project_code

MAX_PHASES = 30
MAX_MILESTONES = 100
MAX_TEAM = 100


def _opt(max_length: int, label: str) -> Callable[[str | None], str | None]:
    def check(value: str | None) -> str | None:
        return clean_optional_text(value, max_length=max_length, label=label, multiline=False)

    return check


# --- Pre-Projects -----------------------------------------------------------------------------


class PreProjectCreate(BaseModel):
    """A new Pre-Project (the Manager; later Pitch fills the same fields)."""

    model_config = ConfigDict(extra="forbid")

    client_name: str = Field(max_length=200)
    client_organisation_id: uuid.UUID | None = None
    contact_name: str | None = Field(default=None, max_length=200)
    contact_position: str | None = Field(default=None, max_length=200)
    account_manager_id: uuid.UUID | None = Field(default=None, description="An Account Manager.")
    project_manager_id: uuid.UUID | None = Field(default=None, description="A Project Manager.")
    problem_statement: str | None = Field(default=None, max_length=10_000)
    project_type: str | None = Field(default=None, max_length=100, description="Picklist value.")
    size_tier: str | None = Field(default=None, max_length=100, description="Picklist value.")
    status: str | None = Field(default=None, max_length=100, description="Left out: the first.")
    decision_date: date | None = Field(default=None, description="The client's target decision.")
    second_meeting_date: date | None = None
    source_ref: str | None = Field(default=None, max_length=100, description="The Pitch id.")

    @field_validator("client_name")
    @classmethod
    def _client(cls, value: str) -> str:
        return clean_text(value, label="Client")

    _contact = field_validator("contact_name", "contact_position", "source_ref")(_opt(200, "Value"))

    @field_validator("problem_statement")
    @classmethod
    def _problem(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=10_000, label="Problem statement")

    @field_validator("decision_date", "second_meeting_date")
    @classmethod
    def _date(cls, value: date | None) -> date | None:
        return check_date(value, "The date")


class PreProjectUpdate(BaseModel):
    """The details of a Pre-Project are locked. Only the PM is still assigned, by the Manager; any
    other field is refused (422)."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    project_manager_id: uuid.UUID | None


class PreProjectBrief(BaseModel):
    id: uuid.UUID
    code: str
    client_name: str
    contact_name: str | None
    account_manager: PersonBrief | None
    project_manager: PersonBrief | None
    project_type: str | None
    size_tier: str | None
    status: str
    decision_date: date | None
    offer_status: OfferStatus | None
    offer_missing: bool = Field(
        description="Nobody has added an offer yet. False with `offer_status` null: the viewer is "
        "the PM and the offer has not been sent to them."
    )
    project_id: uuid.UUID | None
    updated_at: datetime


class PreProjectOut(PreProjectBrief):
    client_organisation_id: uuid.UUID | None
    contact_position: str | None
    problem_statement: str | None
    second_meeting_date: date | None
    source_ref: str | None
    version: int
    created_at: datetime
    can_assign: bool = Field(
        description="Assign the PM and set the status (Manager). Everything else is locked."
    )


class PreProjectListOut(BaseModel):
    items: list[PreProjectBrief]
    total: int
    page: int
    page_size: int
    can_create: bool = Field(default=False, description="The user may add a Pre-Project (Manager).")


class PreProjectOptions(BaseModel):
    """The picklists of the detail form, and who can be PM or AM."""

    project_types: list[str]
    size_tiers: list[str]
    statuses: list[str]
    project_managers: list[PersonBrief]
    account_managers: list[PersonBrief]
    team: list[PersonBrief] = Field(description="Who can be a team member in an offer.")


# --- Project Offer ----------------------------------------------------------------------------


class OfferPhase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=200)
    start_date: date
    end_date: date

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return clean_text(value, label="Phase name")

    @field_validator("start_date", "end_date")
    @classmethod
    def _date(cls, value: date) -> date:
        check_date(value, "The date")
        return value

    @model_validator(mode="after")
    def _order(self) -> Self:
        if self.end_date < self.start_date:
            raise ValueError("A phase cannot end before it starts.")
        return self


class OfferMilestone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(max_length=200)
    phase: str | None = Field(default=None, max_length=200, description="A phase name.")
    due_date: date
    deliverable: str | None = Field(default=None, max_length=2000)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        return clean_text(value, label="Milestone title")

    @field_validator("phase")
    @classmethod
    def _phase(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=200, label="Phase", multiline=False)

    @field_validator("deliverable")
    @classmethod
    def _deliverable(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=2000, label="Deliverable")

    @field_validator("due_date")
    @classmethod
    def _date(cls, value: date) -> date:
        check_date(value, "The date")
        return value


def _check_plan(phases: list[OfferPhase], milestones: list[OfferMilestone]) -> None:
    names = {p.name.lower() for p in phases}
    if len(names) != len(phases):
        raise ValueError("Two phases have the same name.")
    for m in milestones:
        if m.phase and m.phase.lower() not in names:
            raise ValueError(f"Milestone “{m.title}”: the phase “{m.phase}” is not in the list.")


class OfferForm(BaseModel):
    """The content of an offer as stored. Offers saved before 0049 have no project name, code or
    team; `OfferInput` is what a new one must bring."""

    model_config = ConfigDict(extra="forbid")

    client: str = Field(max_length=200)
    project_name: str | None = Field(default=None, max_length=200)
    project_code: str | None = Field(default=None, max_length=40)
    team: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_TEAM)
    summary: str | None = Field(default=None, max_length=20_000)
    scope: str | None = Field(default=None, max_length=20_000)
    phases: list[OfferPhase] = Field(default_factory=list, max_length=MAX_PHASES)
    milestones: list[OfferMilestone] = Field(default_factory=list, max_length=MAX_MILESTONES)

    @model_validator(mode="after")
    def _links(self) -> Self:
        _check_plan(self.phases, self.milestones)
        return self


class ProjectOfferInput(BaseModel):
    """The offer of a project that exists already. Its name, code, client and team are the
    project's; the project itself is not changed."""

    model_config = ConfigDict(extra="forbid")

    summary: str | None = Field(default=None, max_length=20_000)
    scope: str | None = Field(default=None, max_length=20_000)
    phases: list[OfferPhase] = Field(max_length=MAX_PHASES, description="At least one.")
    milestones: list[OfferMilestone] = Field(max_length=MAX_MILESTONES, description="At least one.")

    @field_validator("phases")
    @classmethod
    def _phases(cls, value: list[OfferPhase]) -> list[OfferPhase]:
        if not value:
            raise ValueError("Add at least one phase.")
        return value

    @field_validator("milestones")
    @classmethod
    def _milestones(cls, value: list[OfferMilestone]) -> list[OfferMilestone]:
        if not value:
            raise ValueError("Add at least one milestone.")
        return value

    @field_validator("summary", "scope")
    @classmethod
    def _text(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=20_000, label="Text")

    @model_validator(mode="after")
    def _links(self) -> Self:
        _check_plan(self.phases, self.milestones)
        return self


class OfferInput(ProjectOfferInput):
    """What the Account Manager or the Manager saves on a Pre-Project. The project is created from
    exactly this, without a further form, so nothing the project needs may be missing. The client
    is the Pre-Project's."""

    project_name: str = Field(max_length=200)
    project_code: str = Field(max_length=40, description="2-20 characters, not used yet.")
    team: list[uuid.UUID] = Field(
        max_length=MAX_TEAM,
        description="At least one person; the accepting PM leads the project in any case.",
    )

    @field_validator("project_name")
    @classmethod
    def _project_name(cls, value: str) -> str:
        return clean_text(value, label="Project name")

    @field_validator("project_code")
    @classmethod
    def _project_code(cls, value: str) -> str:
        return clean_project_code(value)

    @field_validator("team")
    @classmethod
    def _team(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        if not value:
            raise ValueError("Add at least one team member.")
        return list(dict.fromkeys(value))


class OfferSave(BaseModel):
    """Save and lock. Only while there is no offer, or to complete one from before the lock."""

    model_config = ConfigDict(extra="forbid")

    form: OfferInput
    version: int | None = Field(
        default=None, ge=1, description="The offer's version, when it already exists."
    )


class ProjectOfferSave(BaseModel):
    model_config = ConfigDict(extra="forbid")

    form: ProjectOfferInput


class OfferPlan(BaseModel):
    """What was found in a file that is not saved yet: a proposal to complete in the form."""

    phases: list[OfferPhase]
    milestones: list[OfferMilestone]


class OfferStep(BaseModel):
    """Send to the PM, or accept."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class OfferVersionOut(BaseModel):
    id: uuid.UUID
    number: int
    source: OfferSource
    file_name: str | None
    size_bytes: int | None
    created_by: PersonBrief
    created_at: datetime
    has_phases: bool = Field(description="The version has phases or milestones to build from.")


class OfferOut(BaseModel):
    id: uuid.UUID
    pre_project_id: uuid.UUID | None
    project_id: uuid.UUID | None
    status: OfferStatus
    current_version: int
    version: int
    versions: list[OfferVersionOut] = Field(description="Newest first; older ones stay available.")
    form: OfferForm | None = Field(
        description="The newest version's content. Null for a file uploaded to a delivery project."
    )
    team: list[PersonBrief] = Field(description="The team members named in `form`.")
    can_send: bool = Field(description="Locked, and the viewer may send it to the PM.")
    can_accept: bool = Field(description="Sent, and the viewer is the PM.")
    updated_at: datetime


class OfferState(BaseModel):
    """The Project Offer section of a Pre-Project or a delivery project: none yet, or the offer."""

    offer: OfferOut | None
    can_add: bool = Field(
        description="May add the offer (none yet), or complete one from before the lock."
    )
    missing: bool = Field(
        description="Show the warning “Project Offer missing”: a Pre-Project or an external "
        "project without an offer."
    )
    not_sent: bool = Field(
        default=False,
        description="There is an offer, but it has not been sent to the viewer (the PM) yet.",
    )


class ProjectFromOfferOut(BaseModel):
    project_id: uuid.UUID
    code: str
    phases: int
    milestones: int
    team: int = Field(description="Team members, without the PM who leads the project.")


# --- documents on a Pre-Project ---------------------------------------------------------------


class DocumentOut(BaseModel):
    id: uuid.UUID
    file_name: str
    content_type: str
    size_bytes: int
    uploaded_by: PersonBrief | None
    created_at: datetime


class DocumentList(BaseModel):
    items: list[DocumentOut]
    can_upload: bool = Field(description="The Manager and the record's PM may upload.")
