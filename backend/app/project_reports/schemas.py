import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.change_requests.models import ChangeRequestStatus
from app.common.borek_page import (
    BorekDocument,
    BorekPage,
    DocCard,
    DocChapter,
    DocConclusion,
)
from app.common.validation import check_date, clean_optional_text, clean_text
from app.organisations.schemas import PersonBrief
from app.portfolio_health.report_schemas import ReportSection
from app.project_reports.models import Audience, PeriodKind, ReportKind

MAX_PERIOD_DAYS = 3 * 366
MAX_PROMPT_CHARS = 4_000
AI_AVAILABLE = "Reports can be written from a prompt; false = no AI provider is set up."
# Who a report can go to: the team's reports (project leads read every one anyway) and a client's.
TeamAudience = Literal[Audience.ACCOUNT_MANAGER, Audience.CLIENT, Audience.MANAGER]
ClientAudience = Literal[Audience.PROJECT_MANAGER, Audience.ACCOUNT_MANAGER, Audience.MANAGER]


# --- content (the snapshot) -------------------------------------------------------------------


class Kpi(BaseModel):
    key: str = Field(description="Stable id, e.g. total, completed, remaining, completion.")
    label: str
    value: str = Field(description="Ready to show (numbers as text, percent with %).")


class DistributionItem(BaseModel):
    label: str = Field(description="Status name.")
    category: str | None = Field(description="Status category (todo, done ...) for colours.")
    count: int


class Fact(BaseModel):
    key: str = Field(description="Stable id, e.g. status, health, target, pm, next_action.")
    label: str
    value: str


class Table(BaseModel):
    key: str = Field(description="Stable id, e.g. tasks, milestones, change_requests.")
    heading: str
    columns: list[str]
    rows: list[list[str]] = Field(description="Cells as text; dates ISO (YYYY-MM-DD).")
    total_rows: int = Field(description="Rows before the cut at MAX_ROWS.")


class WrittenTable(BaseModel):
    columns: list[str]
    rows: list[list[str]]


class WrittenSection(BaseModel):
    """One section of a report written by AI."""

    heading: str
    text: str = Field(description="Paragraphs separated by a blank line.")
    table: WrittenTable | None = None


class ReportLanguage(StrEnum):
    EN = "en"
    DE = "de"


class ReportDocument(BaseModel):
    """The report as the project team reads it on the Borek A4 pages. Written when the report is
    generated, in one language, and never recomputed. It can hold internal data: it is left out of
    everything a client gets (see service.client_view)."""

    language: ReportLanguage = ReportLanguage.EN
    client: str | None
    as_of: date
    project_manager: str | None
    subtitle: str
    cover_columns: list[DocCard] = Field(description="Project, Status and Team.")
    in_short: list[str] = Field(description="Three sentences.")
    chapters: list[DocChapter]
    conclusion: DocConclusion


class ReportContent(BaseModel):
    """What the report shows, generic so the preview and the PDF render every type the same
    way: KPI tiles, a status distribution, label/value facts and tables."""

    kpis: list[Kpi] = []
    distribution: list[DistributionItem] = []
    facts: list[Fact] = []
    sections: list[ReportSection] = Field(
        default=[],
        description="Project status: the six sections of the Project Health report, in order.",
    )
    tables: list[Table] = []
    written: list[WrittenSection] = Field(default=[], description="Other (AI): the written report.")
    document: ReportDocument | None = Field(
        default=None,
        description="The Borek report page of the team; null for a client's own reports and for "
        "reports from before it existed.",
    )


# --- input ------------------------------------------------------------------------------------


class MilestoneFilter(StrEnum):
    REACHED = "reached"  # done
    AHEAD = "ahead"  # not reached yet and not past its due date
    LATE = "late"  # not reached and past its due date


class ReportFilters(BaseModel):
    """Narrows the data of a report; every field is optional, an empty list = no filter.
    - tasks: `status_ids`, `assignee_ids` (`unassigned` for tasks nobody has), `sprint_id`;
    - milestones: `milestone_states` (reached / ahead / late);
    - change_requests: `request_statuses` (pending, in_review, waiting_for_client,
      approved, declined).
    The other types take no filters."""

    model_config = ConfigDict(extra="forbid")

    status_ids: list[uuid.UUID] = Field(default=[], max_length=100)
    assignee_ids: list[uuid.UUID] = Field(default=[], max_length=100)
    unassigned: bool = False
    sprint_id: uuid.UUID | None = None
    milestone_states: list[MilestoneFilter] = Field(default=[], max_length=3)
    request_statuses: list[str] = Field(default=[], max_length=5)

    @field_validator("request_statuses")
    @classmethod
    def _statuses(cls, value: list[str]) -> list[str]:
        allowed = {status.value for status in ChangeRequestStatus}
        bad = [v for v in value if v not in allowed]
        if bad:
            raise ValueError("request_statuses: " + ", ".join(sorted(allowed)) + ".")
        return sorted(set(value))

    def is_empty(self) -> bool:
        return not self.model_dump(exclude_defaults=True)


def _title(value: str | None) -> str | None:
    return None if value is None else clean_text(value, label="title")


class ReportSettings(BaseModel):
    """Generate (POST) and Edit (PUT, same fields + version). Periods:
    - tasks, change_requests: `custom` with period_start and period_end;
    - milestones: `custom`, or `overall` for every milestone;
    - steering, ai: `overall`;
    - project_status: `overall` (no dates) or `weekly` (period_start = any day of the week;
      saved as that Monday to Sunday);
    - other: `overall`, `weekly` or `custom`; `title` is required, and either `summary` (written by
      the person) or `prompt` (the AI writes the summary from the project's data);
    - ai: `prompt` = what the report should show. Without it an existing AI report keeps its text
      (Edit only)."""

    model_config = ConfigDict(extra="forbid")

    kind: ReportKind
    period_kind: PeriodKind | None = Field(
        default=None,
        description="Left out: custom, overall for project_status, steering, ai and other.",
    )
    period_start: date | None = None
    period_end: date | None = None
    title: str | None = Field(
        default=None, max_length=200, description="Left out: a title for the type."
    )
    summary: str | None = Field(default=None, description="The expert summary (free text).")
    filters: ReportFilters = Field(
        default_factory=ReportFilters, description="Narrow the data (see ReportFilters)."
    )
    prompt: str | None = Field(
        default=None,
        description="Only for types ai and other: what the AI should write about (at most "
        f"{MAX_PROMPT_CHARS} characters). The answer becomes the report's `summary`.",
    )
    language: ReportLanguage | None = Field(
        default=None,
        description="The language of the report page: en or de. Left out: en.",
    )
    for_client: bool = Field(
        default=False,
        description="Only with `prompt`: write it only from what the client may see. A report "
        "written without this can not be shared with the client portal.",
    )

    client_data: bool = False

    _clean_title = field_validator("title")(_title)

    @field_validator("period_start", "period_end")
    @classmethod
    def _clean_date(cls, value: date | None) -> date | None:
        return check_date(value, "The date")

    @field_validator("summary")
    @classmethod
    def _clean_summary(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=20_000, label="summary")

    @field_validator("prompt")
    @classmethod
    def _clean_prompt(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=4_000, label="prompt")

    @model_validator(mode="after")
    def _period(self) -> Self:
        default = (
            PeriodKind.OVERALL
            if self.kind
            in (ReportKind.PROJECT_STATUS, ReportKind.OTHER, ReportKind.STEERING, ReportKind.AI)
            else PeriodKind.CUSTOM
        )
        kind = self.period_kind or default
        self.period_kind = kind
        by_kind: dict[ReportKind, set[PeriodKind]] = {
            ReportKind.PROJECT_STATUS: {PeriodKind.OVERALL, PeriodKind.WEEKLY},
            ReportKind.OTHER: set(PeriodKind),
            ReportKind.MILESTONES: {PeriodKind.OVERALL, PeriodKind.CUSTOM},
            ReportKind.STEERING: {PeriodKind.OVERALL},
            ReportKind.AI: {PeriodKind.OVERALL},
        }
        allowed = by_kind.get(self.kind, {PeriodKind.CUSTOM})
        if kind not in allowed:
            raise ValueError(
                f"period_kind for {self.kind.value}: "
                + ", ".join(sorted(k.value for k in allowed))
                + "."
            )
        if kind == PeriodKind.OVERALL:
            if self.period_start or self.period_end:
                raise ValueError("An overall report has no dates.")
        elif kind == PeriodKind.WEEKLY:
            if self.period_start is None:
                raise ValueError("A weekly report needs period_start (a day of the week).")
            monday = date.fromordinal(self.period_start.toordinal() - self.period_start.weekday())
            self.period_start = monday
            self.period_end = date.fromordinal(monday.toordinal() + 6)
        else:
            if self.period_start is None or self.period_end is None:
                raise ValueError("period_start and period_end are required.")
            if self.period_end < self.period_start:
                raise ValueError("period_end must not be before period_start.")
            if (self.period_end - self.period_start).days > MAX_PERIOD_DAYS:
                raise ValueError("The reporting period can be at most 3 years.")
        if (
            self.kind == ReportKind.OTHER
            and not self.prompt
            and (not self.title or not self.summary)
        ):
            raise ValueError("A report of type other needs a title and a summary or a prompt.")
        if self.prompt:
            if self.kind not in (ReportKind.OTHER, ReportKind.AI):
                raise ValueError("Only a report of type ai or other takes a prompt.")
            if self.summary:
                raise ValueError("Send a summary or a prompt, not both.")
            self.language = self.language or ReportLanguage.EN
        elif self.for_client:
            raise ValueError("for_client is only used with a prompt.")
        if self.kind == ReportKind.AI and self.summary:
            raise ValueError("An AI report has no summary of its own.")
        used = set(self.filters.model_dump(exclude_defaults=True))
        allowed_filters = {
            ReportKind.TASKS: {"status_ids", "assignee_ids", "unassigned", "sprint_id"},
            ReportKind.MILESTONES: {"milestone_states"},
            ReportKind.CHANGE_REQUESTS: {"request_statuses"},
        }.get(self.kind, set())
        if used - allowed_filters:
            raise ValueError(
                f"Filter not available for {self.kind.value}: "
                + ", ".join(sorted(used - allowed_filters))
                + "."
            )
        return self


class ReportEdit(ReportSettings):
    version: int = Field(ge=1)


class ReportShare(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    audiences: list[TeamAudience] = Field(
        max_length=3,
        description="Who can view it: the full list (replaces the previous one; [] = nobody).",
    )


class ClientReportShare(BaseModel):
    """Send a client's own report to the project team."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    audiences: list[ClientAudience] = Field(
        max_length=3,
        description="Who can view it: the full list (replaces the previous one; [] = nobody).",
    )


# --- output -----------------------------------------------------------------------------------


class ReportBrief(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    kind: ReportKind
    title: str
    period_kind: PeriodKind
    period_start: date | None
    period_end: date | None
    prepared_by: PersonBrief
    from_client: bool = Field(
        description="Made by a client contact in the portal: the team can read and download it."
    )
    generated_at: datetime
    shared_with: list[Audience]
    shared_at: datetime | None = Field(description="Last time the audiences were changed.")
    shared_by: PersonBrief | None
    written_by_ai: bool = Field(description="The text was written by AI.")
    reviewed_by: PersonBrief | None = Field(
        default=None, description="Who confirmed they read this AI report; null until someone did."
    )
    reviewed_at: datetime | None = None
    version: int
    created_at: datetime
    updated_at: datetime


class ReportAi(BaseModel):
    """How the AI wrote the summary. Never part of what a client reads."""

    prompt: str
    language: ReportLanguage
    for_client: bool = Field(
        description="Written only from what the client may see; else sharing it with the client "
        "answers 409 AI_REPORT_INTERNAL."
    )
    edited: bool = Field(default=False, description="Someone changed the text afterwards.")


class ReportOut(ReportBrief):
    filters: ReportFilters
    project_name: str
    project_code: str
    client_name: str | None
    summary: str | None
    prompt: str | None = Field(
        description="Other (AI): what the author asked for; only for the people who can edit it."
    )
    client_data: bool = Field(
        description="False for a Steering summary and for an AI report written from the team's "
        "data: they cannot be shared with the client."
    )
    content: ReportContent
    ai: ReportAi | None = Field(
        default=None, description="Set when the AI wrote the summary from a prompt."
    )


class ReportPages(BaseModel):
    """The report as A4 pages, 794 x 1123 CSS pixels each. The PDF is painted from the same
    positions, so the preview and the PDF are the same page."""

    width: int
    height: int
    pages: list[BorekPage]
    document: BorekDocument = Field(description="The same text in reading order.")


class ReportReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class ReportListOut(BaseModel):
    items: list[ReportBrief]
    total: int
    page: int
    page_size: int
    ai_available: bool = Field(description=AI_AVAILABLE)


class ReportChoice(BaseModel):
    id: uuid.UUID
    name: str


class ClientReportOptions(BaseModel):
    """What the client's Generate report and Send report dialogs offer."""

    statuses: list[ReportChoice] = Field(description="Task statuses, in board order.")
    assignees: list[ReportChoice] = Field(description="People with a task in the project.")
    recipients: list[Audience] = Field(
        description="Roles with an active person on this project, so a report can reach someone."
    )
    ai: bool = Field(description="Other (AI) is available.")


class TeamReportOptions(BaseModel):
    ai: bool = Field(description="Other (AI) is available.")
    ai_report: bool = Field(description="Reports of type ai are available.")
    can_generate: bool = Field(
        description="This person may generate, edit, review and share reports in this project now."
    )


class ClientReportBrief(BaseModel):
    id: uuid.UUID
    kind: ReportKind
    title: str
    period_kind: PeriodKind
    period_start: date | None
    period_end: date | None
    prepared_by: str = Field(description="Name.")
    shared_at: datetime | None = Field(
        description="Null = a draft of the client's own that nobody else sees."
    )


class ClientReportDetail(ClientReportBrief):
    project_name: str
    client_name: str | None
    summary: str | None
    content: ReportContent
    generated_at: datetime
    written_by_ai: bool = Field(
        description="The client's own report, written by the AI. Always false for reports of the "
        "project team."
    )


class ClientReportListOut(BaseModel):
    items: list[ClientReportBrief]
    total: int
    ai_available: bool = Field(description=AI_AVAILABLE)
