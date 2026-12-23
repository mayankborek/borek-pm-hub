"""The Project Health report of one project (CR 5): the same six sections, in the same order, for
every project. The screen, the PDF and the "Project status" report all draw this one object, so
they cannot disagree."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.organisations.schemas import OrganisationBrief, PersonBrief
from app.portfolio_health.models import BlockerStatus, ClientStatus
from app.portfolio_health.schemas import (
    HealthLevel,
    HealthMilestone,
    HealthPhase,
    HealthReason,
)

SECTIONS = ("overall", "schedule", "scope", "delivery", "risks", "client")


class Rag(StrEnum):
    GREEN = "green"
    AMBER = "amber"
    RED = "red"


class ReportOverall(BaseModel):
    """a. Overall health, the reporting date and a one-line reason."""

    level: HealthLevel
    rag: Rag = Field(description="green = on track, amber = needs attention, red = intervention.")
    reporting_date: date
    reason: str = Field(description="One line: the worst reason, or that nothing is wrong.")
    reasons: list[HealthReason]


class ReportSchedule(BaseModel):
    """b. Schedule: phase progress and the next milestones."""

    overall_progress: int | None = Field(description="The shared Overall project progress.")
    planned_progress: int | None
    phases: list[HealthPhase] = Field(description="Every phase, in order, with its done share.")
    next_milestones: list[HealthMilestone] = Field(description="Up to three, soonest first.")
    late_milestones: int


class ReportChangeRequest(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    status: str
    size: str | None
    schedule_impact: str | None = Field(description="E.g. '3 days'; null = not assessed.")


class ReportScope(BaseModel):
    """c. Scope: open change requests and their impact."""

    open_change_requests: int
    not_assessed: int = Field(description="Open requests without a schedule impact yet.")
    items: list[ReportChangeRequest] = Field(description="Newest first, at most five.")


class ReportDelivery(BaseModel):
    """d. Delivery: open, on-hold and past-due tasks."""

    open: int
    on_hold: int
    past_due: int
    completed: int
    total: int


class RiskKind(StrEnum):
    RISK = "risk"
    ISSUE = "issue"
    BLOCKED_TASK = "blocked_task"


class ReportRiskItem(BaseModel):
    kind: RiskKind
    id: uuid.UUID
    ref: str = Field(description="R-01, I-02 or the task key.")
    title: str
    detail: str | None
    owner: PersonBrief | None = Field(description="Null = nobody owns it yet (shown as such).")


class ReportRisks(BaseModel):
    """e. Risks and blockers: the top open items, each with an owner."""

    total_open: int
    items: list[ReportRiskItem] = Field(description="Most severe first, at most five.")


class ReportAttentionItem(BaseModel):
    id: uuid.UUID
    text: str
    item_type: str
    state: str


class ReportClient(BaseModel):
    """f. Client status and the items that need management attention."""

    has_client: bool
    status: ClientStatus
    reason: str | None
    updated_at: datetime | None
    updated_by: PersonBrief | None
    stale: bool
    blocker_status: BlockerStatus
    blocker_note: str | None
    attention_open: int
    attention_items: list[ReportAttentionItem] = Field(description="Open ones, at most five.")


class ProjectHealthReportOut(BaseModel):
    project_id: uuid.UUID
    code: str
    name: str
    client_organisation: OrganisationBrief | None
    leads: list[PersonBrief]
    project_status: str = Field(description="The project's status (active, cancelled ...).")
    read_only: bool = Field(
        description="True for an archived or cancelled project: still readable and exportable, "
        "but not in the active lists and nothing on it can be changed."
    )
    overall: ReportOverall
    schedule: ReportSchedule
    scope: ReportScope
    delivery: ReportDelivery
    risks: ReportRisks
    client: ReportClient
    sections: list["ReportSection"] = Field(
        default=[],
        description="The six sections as the PDF draws them (same facts, tables and colours): "
        "the screen renders these, so the screen and the PDF cannot disagree.",
    )


# --- the report as ordered sections (what the PDF and the "Project status" report draw) --------


class SectionFact(BaseModel):
    label: str
    value: str
    colour: str | None = Field(
        default=None, description="green / amber / red / neutral: the value's status colour."
    )


class SectionTable(BaseModel):
    columns: list[str]
    rows: list[list[str]]


class ReportSection(BaseModel):
    """One of the six cards, ready to draw: heading, status word, label / value rows and an
    optional table. `facts` and `table` both empty = "Nothing to report"."""

    key: str
    title: str
    colour: str | None = None
    status: str | None = Field(default=None, description="E.g. Green; shown next to the heading.")
    facts: list[SectionFact] = []
    table: SectionTable | None = None
    note: str | None = None


ProjectHealthReportOut.model_rebuild()
