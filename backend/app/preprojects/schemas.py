import uuid
from collections.abc import Callable
from datetime import date, datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.common.validation import check_date, clean_optional_text, clean_text
from app.organisations.schemas import PersonBrief
from app.preprojects.models import OfferSource, OfferStatus

MAX_PHASES = 30
MAX_MILESTONES = 100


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
    """Send `version` and only what changes; null clears an optional field. Changing the PM or
    the AM is for the Manager."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    client_name: str | None = Field(default=None, max_length=200)
    client_organisation_id: uuid.UUID | None = None
    contact_name: str | None = Field(default=None, max_length=200)
    contact_position: str | None = Field(default=None, max_length=200)
    account_manager_id: uuid.UUID | None = None
    project_manager_id: uuid.UUID | None = None
    problem_statement: str | None = Field(default=None, max_length=10_000)
    project_type: str | None = Field(default=None, max_length=100)
    size_tier: str | None = Field(default=None, max_length=100)
    status: str | None = Field(default=None, max_length=100)
    decision_date: date | None = None
    second_meeting_date: date | None = None

    @field_validator("client_name")
    @classmethod
    def _client(cls, value: str | None) -> str | None:
        return None if value is None else clean_text(value, label="Client")

    _contact = field_validator("contact_name", "contact_position")(_opt(200, "Value"))

    @field_validator("problem_statement")
    @classmethod
    def _problem(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=10_000, label="Problem statement")

    @field_validator("decision_date", "second_meeting_date")
    @classmethod
    def _date(cls, value: date | None) -> date | None:
        return check_date(value, "The date")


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
    can_edit: bool = Field(description="Edit the content and the offer (false = read only).")
    can_assign: bool = Field(description="Assign or change the PM and the AM.")
    can_create_project: bool = Field(description="The PM may create the project (offer accepted).")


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


class OfferForm(BaseModel):
    """The Create offer form: client, summary, scope, phases and milestones."""

    model_config = ConfigDict(extra="forbid")

    client: str = Field(max_length=200)
    summary: str | None = Field(default=None, max_length=20_000)
    scope: str | None = Field(default=None, max_length=20_000)
    phases: list[OfferPhase] = Field(default_factory=list, max_length=MAX_PHASES)
    milestones: list[OfferMilestone] = Field(default_factory=list, max_length=MAX_MILESTONES)

    @field_validator("client")
    @classmethod
    def _client(cls, value: str) -> str:
        return clean_text(value, label="Client")

    @field_validator("summary", "scope")
    @classmethod
    def _text(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=20_000, label="Text")

    @model_validator(mode="after")
    def _links(self) -> Self:
        names = {p.name.lower() for p in self.phases}
        if len(names) != len(self.phases):
            raise ValueError("Two phases have the same name.")
        for m in self.milestones:
            if m.phase and m.phase.lower() not in names:
                raise ValueError(
                    f"Milestone “{m.title}”: the phase “{m.phase}” is not in the list."
                )
        return self


class OfferSave(BaseModel):
    """Create offer / Save: every save is a new version."""

    model_config = ConfigDict(extra="forbid")

    form: OfferForm
    version: int | None = Field(
        default=None, ge=1, description="The offer's version, when it already exists."
    )


class OfferStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    status: OfferStatus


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
    form: OfferForm | None = Field(description="The newest version, when it was made by the form.")
    extraction: OfferForm | None = Field(
        description="Phases and milestones found in the newest uploaded file (to review)."
    )
    can_edit: bool
    can_create_project: bool = Field(description="Accepted, and the viewer is the PM.")
    updated_at: datetime


class OfferState(BaseModel):
    """The Project Offer section of a Pre-Project or a delivery project: none yet, or the offer."""

    offer: OfferOut | None
    can_edit: bool = Field(description="May upload or create the first version.")


class ProjectFromOffer(BaseModel):
    """The reviewed preview, confirmed: the project and exactly these phases and milestones."""

    model_config = ConfigDict(extra="forbid")

    offer_version: int = Field(ge=1, description="The offer's version the PM reviewed.")
    code: str = Field(max_length=40)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    start_date: date | None = None
    target_end_date: date | None = None
    client_organisation_id: uuid.UUID | None = None
    phases: list[OfferPhase] = Field(default_factory=list, max_length=MAX_PHASES)
    milestones: list[OfferMilestone] = Field(default_factory=list, max_length=MAX_MILESTONES)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return clean_text(value, label="Name")

    @model_validator(mode="after")
    def _links(self) -> Self:
        OfferForm(
            client="x", phases=self.phases, milestones=self.milestones
        )  # same checks as the form
        return self


class ProjectFromOfferOut(BaseModel):
    project_id: uuid.UUID
    code: str
    phases: int
    milestones: int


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
