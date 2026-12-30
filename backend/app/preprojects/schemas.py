import uuid
from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated, Any, Self

from pydantic import (
    AliasChoices,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.common.validation import (
    MAX_DATE,
    MIN_DATE,
    check_date,
    clean_optional_text,
    clean_text,
    has_control_chars,
)
from app.organisations.schemas import OrganisationBrief, PersonBrief
from app.preprojects.models import OfferSource, OfferStatus
from app.projects.schemas import clean_project_code

MAX_PHASES = 30
MAX_MILESTONES = 100
MAX_TEAM = 100
MAX_CONTACTS = 50
MAX_PAGE_NUMBER = 10_000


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
    made_from_offer: bool = Field(
        description="The Pre-Project began with the upload of its offer. Until AI has read it, "
        "`client_name` is then only the name of the file."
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


class OfferCard(BaseModel):
    """What a list shows of an offer. Reading it is not a view of the offer."""

    file_name: str | None = Field(description="The uploaded file. Null: written with the form.")
    created_by: PersonBrief | None = Field(description="Who uploaded the file (or saved the form).")
    created_at: datetime
    client: str | None = Field(
        description="The client of the offer. Null: not known yet, see `made_from_offer`."
    )
    project_name: str | None
    summary: str | None = Field(description="The beginning of it.")
    start_date: date | None
    end_date: date | None
    phases: int = Field(description="How many.")
    milestones: int = Field(description="How many.")
    sent_by: PersonBrief | None
    sent_at: datetime | None = Field(description="Null also for offers sent before this was kept.")


class PreProjectListItem(PreProjectBrief):
    offer: OfferCard | None = Field(
        description="Null without an offer, and like `offer_status` for the PM until it is sent."
    )


class PreProjectListOut(BaseModel):
    items: list[PreProjectListItem]
    total: int
    page: int
    page_size: int
    can_create: bool = Field(default=False, description="The user may add a Pre-Project (Manager).")


class WaitingOffersOut(BaseModel):
    waiting: int = Field(description="Offers sent to the viewer and not accepted yet.")


class PreProjectOptions(BaseModel):
    """The picklists of the detail form, and who can be PM or AM."""

    project_types: list[str]
    size_tiers: list[str]
    statuses: list[str]
    project_managers: list[PersonBrief]
    account_managers: list[PersonBrief]
    team: list[PersonBrief] = Field(description="Who can be a team member in an offer.")


# --- Project Offer ----------------------------------------------------------------------------


# The page of the file an item was found on.
SourcePage = Annotated[int | None, Field(ge=1, le=MAX_PAGE_NUMBER)]


class _PhaseFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return clean_text(value, label="Phase name")

    @field_validator("description")
    @classmethod
    def _description(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=2000, label="Description")

    @field_validator("start_date", "end_date")
    @classmethod
    def _date(cls, value: date | None) -> date | None:
        return check_date(value, "The date")


class DraftPhase(_PhaseFields):
    """A phase of an offer that is still checked: the offer may not state its dates."""

    page: SourcePage = Field(default=None, description="The page of the file it was found on.")


class OfferPhase(DraftPhase):
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _order(self) -> Self:
        if self.end_date < self.start_date:
            raise ValueError("A phase cannot end before it starts.")
        return self


class _MilestoneFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(max_length=200)
    phase: str | None = Field(default=None, max_length=200, description="A phase name.")
    due_date: date | None = None
    deliverable: str | None = Field(
        default=None, max_length=2000, description="Also the acceptance criterion."
    )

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
    def _date(cls, value: date | None) -> date | None:
        return check_date(value, "The date")


class DraftMilestone(_MilestoneFields):
    """A milestone of an offer that is still checked: the offer may not state its date."""

    page: SourcePage = Field(default=None, description="The page of the file it was found on.")


class OfferMilestone(DraftMilestone):
    due_date: date


class OfferContact(BaseModel):
    """A person on the client's side named in the offer."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=200)
    role: str | None = Field(default=None, max_length=200)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return clean_text(value, label="Contact name")

    _role = field_validator("role")(_opt(200, "Role"))


def _check_plan(phases: list[OfferPhase], milestones: list[OfferMilestone]) -> None:
    names = {p.name.lower() for p in phases}
    if len(names) != len(phases):
        raise ValueError("Two phases have the same name.")
    for m in milestones:
        if m.phase and m.phase.lower() not in names:
            raise ValueError(f"Milestone “{m.title}”: the phase “{m.phase}” is not in the list.")


class _OfferDetails(BaseModel):
    """What an offer says about the project as a whole."""

    model_config = ConfigDict(extra="forbid")

    project_name: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, max_length=20_000)
    description: str | None = Field(default=None, max_length=20_000)
    start_date: date | None = Field(default=None, description="Start of the project.")
    end_date: date | None = Field(default=None, description="End of the project.")
    client_contacts: list[OfferContact] = Field(default_factory=list, max_length=MAX_CONTACTS)


class OfferForm(_OfferDetails):
    """The content of a complete offer as stored. Offers saved before 0049 have no project name,
    code or team; `OfferInput` is what a new one must bring. Offers saved with the form have a
    `scope`; those read by AI have a `description`, dates and client contacts."""

    client: str = Field(max_length=200)
    project_code: str | None = Field(default=None, max_length=40)
    team: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_TEAM)
    scope: str | None = Field(default=None, max_length=20_000)
    phases: list[OfferPhase] = Field(default_factory=list, max_length=MAX_PHASES)
    milestones: list[OfferMilestone] = Field(default_factory=list, max_length=MAX_MILESTONES)

    @model_validator(mode="after")
    def _links(self) -> Self:
        _check_plan(self.phases, self.milestones)
        return self


def _read_text(max_length: int, *, one_line: bool = False) -> BeforeValidator:
    """Text as the AI returned it; anything that is not text counts as not found."""

    def read(value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        kept = " ".join(value.split()) if one_line else value
        kept = "".join(c for c in kept if not has_control_chars(c, multiline=True))
        return kept.strip()[:max_length].rstrip() or None

    return BeforeValidator(read)


def _read_date(value: Any) -> date | None:
    """Only a real YYYY-MM-DD date; nothing is guessed from “March 2027” or “week 12”."""
    try:
        found = date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
    except ValueError:
        return None
    return found if found and MIN_DATE <= found <= MAX_DATE else None


def _read_page(value: Any) -> int | None:
    is_page = isinstance(value, int) and not isinstance(value, bool)
    return value if is_page and 1 <= value <= MAX_PAGE_NUMBER else None


def _read_items(limit: int, *names: str) -> BeforeValidator:
    """The items that have a name; one without is dropped, never completed."""

    def named(item: Any) -> bool:
        return isinstance(item, dict) and any(
            isinstance(item.get(n), str) and item[n].strip() for n in names
        )

    def read(value: Any) -> list[Any]:
        return [i for i in value if named(i)][:limit] if isinstance(value, list) else []

    return BeforeValidator(read)


ReadName = Annotated[str | None, _read_text(200, one_line=True)]
ReadLong = Annotated[str | None, _read_text(2000)]
ReadText = Annotated[str | None, _read_text(20_000)]
ReadDate = Annotated[date | None, BeforeValidator(_read_date)]
ReadPage = Annotated[int | None, BeforeValidator(_read_page)]


class _Read(BaseModel):
    """What was read from a file. Never refused because of a gap or an odd value: that value is
    null. Field names are those of the prompt in CR 1; the aliases read rows stored before."""

    model_config = ConfigDict(extra="ignore")


class ReadPhase(_Read):
    name: ReadName = None
    start: ReadDate = Field(None, validation_alias=AliasChoices("start", "start_date"))
    end: ReadDate = Field(None, validation_alias=AliasChoices("end", "end_date"))
    description: ReadLong = None
    page: ReadPage = None


class ReadMilestone(_Read):
    name: ReadName = Field(None, validation_alias=AliasChoices("name", "title"))
    due: ReadDate = Field(None, validation_alias=AliasChoices("due", "due_date"))
    phase: ReadName = None
    acceptance: ReadLong = Field(None, validation_alias=AliasChoices("acceptance", "deliverable"))
    page: ReadPage = None


class ReadContact(_Read):
    name: ReadName = None
    role: ReadName = None


class OfferExtraction(_Read):
    """The original result of reading an offer (`extraction`). Edits go to `OfferDraft`."""

    project_name: ReadName = None
    client: ReadName = None
    summary: ReadText = None
    description: ReadText = None
    start_date: ReadDate = None
    end_date: ReadDate = None
    phases: Annotated[list[ReadPhase], _read_items(MAX_PHASES, "name")] = []
    milestones: Annotated[list[ReadMilestone], _read_items(MAX_MILESTONES, "name", "title")] = []
    client_contacts: Annotated[list[ReadContact], _read_items(MAX_CONTACTS, "name")] = []


class OfferDraft(_OfferDetails):
    """The editable content of an offer that is not sent yet (`form`). What the offer does not say
    is null; it is completed before the offer is sent."""

    client: str | None = Field(default=None, max_length=200)
    phases: list[DraftPhase] = Field(default_factory=list, max_length=MAX_PHASES)
    milestones: list[DraftMilestone] = Field(default_factory=list, max_length=MAX_MILESTONES)

    @classmethod
    def from_extraction(cls, found: OfferExtraction) -> Self:
        """The first draft: exactly what was read. Only the start and end of the project come from
        the phases when the offer does not state them (CR 1)."""
        phases = [
            DraftPhase(
                name=p.name,
                start_date=p.start,
                end_date=p.end,
                description=p.description,
                page=p.page,
            )
            for p in found.phases
            if p.name
        ]
        names = {p.name.lower(): p.name for p in phases}
        return cls(
            project_name=found.project_name,
            client=found.client,
            summary=found.summary,
            description=found.description,
            start_date=found.start_date
            or min((p.start_date for p in phases if p.start_date), default=None),
            end_date=found.end_date
            or max((p.end_date for p in phases if p.end_date), default=None),
            phases=phases,
            milestones=[
                DraftMilestone(
                    title=m.name,
                    due_date=m.due,
                    # Unknown phase: no phase, rather than a link to nothing.
                    phase=names.get(m.phase.lower()) if m.phase else None,
                    deliverable=m.acceptance,
                    page=m.page,
                )
                for m in found.milestones
                if m.name
            ],
            client_contacts=[
                OfferContact(name=c.name, role=c.role) for c in found.client_contacts if c.name
            ],
        )


# --- editing the draft ------------------------------------------------------------------------

SavedIndex = Annotated[
    int | None,
    Field(
        ge=0,
        description="The position (from 0) this row has in the saved `draft`; null for a row that "
        "was added. It keeps the page of the file and, for a phase, its milestones.",
    ),
]


def _row_name(value: str, label: str) -> str:
    """Blank is allowed: a row without a name is dropped when the draft is saved."""
    return clean_text(value, label=label) if value.strip() else ""


class EditPhase(_PhaseFields):
    saved_index: SavedIndex

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _row_name(value, "Phase name")


class EditMilestone(_MilestoneFields):
    saved_index: SavedIndex

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        return _row_name(value, "Milestone title")


class EditContact(OfferContact):
    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _row_name(value, "Contact name")


class OfferEdit(BaseModel):
    """Send only what changes; null clears a text or a date. A list replaces the saved one: a row
    that is left out is removed, and one without a name is dropped. The whole draft is checked, not
    only what is sent: project name, dates of the phases, due dates. The page of an item can not
    be sent."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1, description="The offer's `version` that was edited.")
    project_name: str | None = Field(default=None, max_length=200)
    client: str | None = Field(default=None, max_length=200, description="Legal name.")
    client_organisation_id: uuid.UUID | None = Field(
        default=None,
        description="An existing, active client (`GET /organisations?type=client`); null: none. "
        "`client` keeps the name in the offer.",
    )
    account_manager_id: uuid.UUID | None = Field(
        default=None, description="An active Account Manager. Only a Manager changes it."
    )
    summary: str | None = Field(default=None, max_length=20_000)
    description: str | None = Field(default=None, max_length=20_000)
    start_date: date | None = None
    end_date: date | None = None
    phases: list[EditPhase] = Field(default_factory=list, max_length=MAX_PHASES)
    milestones: list[EditMilestone] = Field(
        default_factory=list,
        max_length=MAX_MILESTONES,
        description="Saved in the order of their due dates. When only `phases` is sent, the saved "
        "milestones follow a renamed phase; those of a removed one have no phase.",
    )
    client_contacts: list[EditContact] = Field(default_factory=list, max_length=MAX_CONTACTS)

    _names = field_validator("project_name", "client")(_opt(200, "Name"))

    @field_validator("summary", "description")
    @classmethod
    def _text(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=20_000, label="Text")

    @field_validator("start_date", "end_date")
    @classmethod
    def _date(cls, value: date | None) -> date | None:
        return check_date(value, "The date")


class OfferIssue(BaseModel):
    field: str = Field(description="e.g. `project_name` or `phases.0.end_date` (from 0).")
    issue: str = Field(
        description="missing, before_start, duplicate, unknown_phase, too_long or unknown_client; "
        "when saving also unknown_row and unknown_value. Of a warning: outside_project, "
        "client_exists, client_archived, "
        "no_account_manager, inactive_account_manager or not_their_client."
    )
    message: str


class OfferSendCheck(BaseModel):
    """Whether the draft is complete enough to be sent to the Project Manager."""

    ready: bool = Field(description="There are no `issues`; warnings do not count.")
    issues: list[OfferIssue]
    warnings: list[OfferIssue] = Field(
        default_factory=list, description="To look at again; the offer can be sent all the same."
    )


class OfferAssignment(BaseModel):
    """The client organisation and the Account Manager of the offer's Pre-Project."""

    client_organisation: OrganisationBrief | None = Field(
        description="The existing client that was selected; null: none."
    )
    account_manager: PersonBrief | None
    project_manager: PersonBrief | None = Field(
        default=None, description="Who the offer goes to, or was sent to."
    )
    suggested_project_manager: PersonBrief | None = Field(
        default=None,
        description="Before sending, while nobody is assigned: who leads the most projects of the "
        "same client. Null when nobody does, or two lead equally many.",
    )
    client_account_managers: list[PersonBrief] = Field(
        default_factory=list, description="For a `draft`: who is assigned to the selected client."
    )
    suggested_account_manager: PersonBrief | None = Field(
        default=None,
        description="The selected client's only Account Manager, while nobody is assigned here. "
        "Nothing is assigned until a Manager sends `account_manager_id`.",
    )
    can_assign_account_manager: bool = Field(
        default=False, description="A `draft`, and the viewer is a Manager."
    )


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


class OfferSend(OfferStep):
    project_manager_id: uuid.UUID | None = Field(
        default=None,
        description="The active Project Manager who gets the offer. Left out: the one the "
        "Pre-Project has already.",
    )


class OfferVersionOut(BaseModel):
    id: uuid.UUID
    number: int
    source: OfferSource
    file_name: str | None
    size_bytes: int | None
    created_by: PersonBrief
    created_at: datetime
    edited_by: PersonBrief | None = Field(
        default=None, description="Who last edited what AI read; null: nobody has."
    )
    edited_at: datetime | None = None
    sent_by: PersonBrief | None = Field(default=None, description="Who sent it to the PM.")
    sent_at: datetime | None = None
    has_phases: bool = Field(description="The version has phases or milestones to build from.")


class OfferReadingOut(BaseModel):
    """How the reading of an uploaded offer went, or goes."""

    page_count: int | None = None
    pages_without_text: list[int] = Field(
        default_factory=list, description="Only a picture: nothing on them could be read."
    )
    failure: str | None = Field(
        default=None,
        description="Why it could not be read: unreadable, too_long, not_configured, timeout, "
        "rate_limited, unavailable, refused, incomplete, invalid, interrupted or file_missing.",
    )
    message: str | None = Field(default=None, description="The same for the user, in English.")
    client: str | None = Field(default=None, description="The client as the file names it.")


class OfferOut(BaseModel):
    id: uuid.UUID
    pre_project_id: uuid.UUID | None
    project_id: uuid.UUID | None
    status: OfferStatus
    current_version: int
    version: int
    versions: list[OfferVersionOut] = Field(description="Newest first; older ones stay available.")
    form: OfferForm | None = Field(
        description="The newest version's content. Null for a file uploaded to a delivery project, "
        "and until the offer is complete: see `draft`."
    )
    draft: OfferDraft | None = Field(
        default=None,
        description="The content while the offer is read and checked (`reading`, `failed`, "
        "`draft`); gaps are null.",
    )
    reading: OfferReadingOut | None = Field(
        default=None,
        description="For an offer that AI reads (`…/from-offer`, `…/offer/from-file`).",
    )
    send_check: OfferSendCheck | None = Field(
        default=None, description="For a `draft`: what is missing before it can be sent."
    )
    assignment: OfferAssignment | None = Field(
        default=None, description="Null for the offer of a project without a Pre-Project."
    )
    team: list[PersonBrief] = Field(description="The team members named in `form`.")
    can_edit: bool = Field(
        default=False, description="A `draft`, and the viewer may edit it (Manager, AM)."
    )
    can_send: bool = Field(
        description="Complete (`draft` without `issues`, or `locked`), and the viewer may send it."
    )
    can_accept: bool = Field(
        description="Sent, the viewer is the PM, and there are no `accept_issues`."
    )
    accept_issues: list[OfferIssue] = Field(
        default_factory=list,
        description="For the PM of a sent offer: why the project can't be created from it now.",
    )
    updated_at: datetime


class OfferState(BaseModel):
    """The Project Offer section of a Pre-Project or a delivery project: none yet, or the offer."""

    offer: OfferOut | None
    can_add: bool = Field(
        description="May add the offer: there is none yet, the one uploaded to an existing "
        "Pre-Project could not be read, or one from before the lock has to be completed."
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
    stakeholders: int = Field(default=0, description="Made from the client contacts.")
    warnings: list[OfferIssue] = Field(
        default_factory=list,
        description="not_their_client: the Account Manager will not see the project.",
    )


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
