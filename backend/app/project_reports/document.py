"""What stands in the Borek report: built once from the project's data when a report is generated
(`build_document`), and turned into pages with its title, type and review line when it is read
(`page_of`).

The sentences come from fixed templates (texts.py), never from AI. Health, milestone states and
due dates are the ones the screens use. Progress in a report counts done tasks against all tasks."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.permissions import may_lead_projects
from app.change_requests.models import OPEN_STATUSES, ChangeRequest
from app.common.borek_page import (
    BorekDocument,
    DocCard,
    DocChapter,
    DocConclusion,
    DocFigure,
    DocTable,
)
from app.milestones import service as roadmap
from app.milestones.schemas import MilestoneOut, MilestoneState, PhaseOut, PhaseStatus
from app.notifications.service import project_leads
from app.organisations.models import Organisation
from app.portfolio_health.report import project_health_report
from app.portfolio_health.report_schemas import ProjectHealthReportOut
from app.portfolio_health.schemas import HealthLevel, HealthReasonCode
from app.project_reports import content as builder
from app.project_reports.models import ProjectReport, ReportKind
from app.project_reports.schemas import (
    Kpi,
    ReportContent,
    ReportDocument,
    ReportFilters,
    ReportLanguage,
    Table,
)
from app.project_reports.texts import (
    DE,
    LEVEL,
    REPORT_TYPE,
    REQUEST_STATUS,
    VERDICT,
    WEEKLY,
    count,
    day,
    listed,
    long_day,
    reason,
    sentence,
    shorten,
    tr,
)
from app.projects.models import Project, ProjectMember
from app.registers.models import DecisionStatus, RegisterItem, RegisterKind
from app.users.models import User

NEXT_MILESTONES = 3  # on the Steering summary
CARD_MILESTONES = 5  # the latest ones on the Done card
ON_COVER = 3  # people named on the cover


@dataclass
class ProjectSource:
    """The project as every report type reads it."""

    project: Project
    client: str | None
    managers: str | None
    team: list[str]  # names, the Project Manager first
    health: ProjectHealthReportOut
    plan: roadmap.Roadmap
    requests: list[ChangeRequest]  # every one, newest first
    decisions: list[tuple[RegisterItem, str | None]]  # open ones with their owner's name

    @property
    def open_requests(self) -> list[ChangeRequest]:
        return [r for r in self.requests if r.status in OPEN_STATUSES]

    @property
    def late(self) -> list[MilestoneOut]:
        return [m for m in self.plan.milestones if m.state is MilestoneState.LATE]

    @property
    def ahead(self) -> list[MilestoneOut]:
        """Not reached yet, the soonest first."""
        return sorted(
            (m for m in self.plan.milestones if not m.done), key=lambda m: (m.due_date, m.code)
        )

    @property
    def progress(self) -> int | None:
        """Done tasks of all tasks in percent; 100 only when every one is done."""
        delivery = self.health.delivery
        return delivery.completed * 100 // delivery.total if delivery.total else None


async def read_project(session: AsyncSession, user: User, project: Project) -> ProjectSource:
    """The caller has checked that the user may read this project's reports."""
    client = (
        await session.get(Organisation, project.client_organisation_id)
        if project.client_organisation_id
        else None
    )
    leads = await session.scalars(
        select(User)
        .where(User.id.in_(await project_leads(session, project.id)))
        .order_by(User.name)
    )
    people = leads.all()
    # A developer can lead a project too; the Project Manager is named when there is one.
    managers = [p.name for p in people if may_lead_projects(p)] or [p.name for p in people]
    members = await session.scalars(
        select(User.name)
        .join(ProjectMember, ProjectMember.user_id == User.id)
        .where(ProjectMember.project_id == project.id)
        .order_by(User.name)
    )
    decisions = await session.execute(
        select(RegisterItem, User.name)
        .outerjoin(User, User.id == RegisterItem.owner_id)
        .where(
            RegisterItem.project_id == project.id,
            RegisterItem.archived_at.is_(None),
            RegisterItem.kind == RegisterKind.DECISION.value,
            RegisterItem.status == DecisionStatus.PROPOSED.value,
        )
        .order_by(RegisterItem.due_date.nulls_last(), RegisterItem.code)
    )
    return ProjectSource(
        project=project,
        client=client.name if client else None,
        managers=", ".join(managers) or None,
        team=managers + [name for name in members if name not in managers],
        health=await project_health_report(session, user, project.id),
        plan=await roadmap.build_roadmap(session, project.id),
        requests=list(
            await session.scalars(
                select(ChangeRequest)
                .where(ChangeRequest.project_id == project.id)
                .order_by(ChangeRequest.created_at.desc(), ChangeRequest.code)
            )
        ),
        decisions=[(item, owner) for item, owner in decisions.all()],
    )


def figures(source: ProjectSource, language: str, *, for_client: bool = False) -> list[Kpi]:
    """The figures of an AI report as it is listed and as a client reads it. `for_client` counts
    only the milestones the client may see."""
    milestones = [m for m in source.plan.milestones if m.client_visible or not for_client]
    delivery = source.health.delivery
    late = sum(m.state is MilestoneState.LATE for m in milestones)
    values = {
        "tasks_done": ("Tasks done", f"{delivery.completed}/{delivery.total}"),
        "milestones_done": (
            "Milestones reached",
            f"{sum(m.done for m in milestones)}/{len(milestones)}",
        ),
        "milestones_overdue": ("Overdue milestones", str(late)),
        "open_change_requests": ("Open change requests", str(len(source.open_requests))),
    }
    return [Kpi(key=k, label=tr(language, label), value=v) for k, (label, v) in values.items()]


# --- sentences ------------------------------------------------------------------------------------


def _verdict(source: ProjectSource, language: str) -> str:
    return tr(language, VERDICT[source.health.overall.level])


def _reasons(source: ProjectSource, language: str) -> str:
    reasons = "; ".join(reason(r, language) for r in source.health.overall.reasons)
    return tr(language, "Reasons: {reasons}.", reasons=reasons) if reasons else ""


def _name(milestone: MilestoneOut) -> str:
    return f"{milestone.code} · {milestone.name}"


def _next_milestone(source: ProjectSource, language: str) -> str:
    if not source.plan.milestones:
        return tr(language, "No milestones are recorded.")
    if not source.ahead:
        return tr(language, "All milestones are done.")
    first = source.ahead[0]
    text = (
        "The next milestone is {name}. It was due on {day}."
        if first.state is MilestoneState.LATE
        else "The next milestone is {name}, due on {day}."
    )
    return tr(language, text, name=_name(first), day=long_day(first.due_date, language))


def _phase(source: ProjectSource) -> PhaseOut | None:
    """The phase the project is in: the first one that has started and is not completed."""
    phases = [out for _, out, _ in source.plan.phases]
    return next((p for p in phases if p.status is PhaseStatus.IN_PROGRESS), None)


def _phase_sentence(source: ProjectSource, language: str) -> str:
    phase = _phase(source)
    if phase is None:
        return ""
    return tr(
        language,
        "{phase} runs until {day}.",
        phase=phase.name,
        day=long_day(phase.end_date, language),
    )


def _overdue_milestones(source: ProjectSource, language: str) -> str:
    if not source.plan.milestones:
        return tr(language, "No milestones are recorded.")
    if not source.late:
        return tr(language, "No milestone is past its due date.")
    codes = listed([m.code for m in source.late], language)
    return tr(language, "Past the due date: {codes}.", codes=codes)


def _reached(source: ProjectSource, language: str) -> str:
    every = source.plan.milestones
    if not every:
        return tr(language, "No milestones are recorded.")
    done = sum(m.done for m in every)
    return tr(language, "{done} of {total} milestones reached.", done=done, total=len(every))


def _totals(source: ProjectSource, language: str) -> str:
    delivery, every = source.health.delivery, source.plan.milestones
    return tr(
        language,
        "{done} of {total} tasks and {reached} of {milestones} milestones are done.",
        done=delivery.completed,
        total=delivery.total,
        reached=sum(m.done for m in every),
        milestones=len(every),
    )


def _to_decide(source: ProjectSource) -> list[str]:
    return [d.code for d, _ in source.decisions] + [r.code for r in source.open_requests]


def _needed(source: ProjectSource, language: str) -> str:
    """What is needed from whom. Change requests are decided by the client, on an internal project
    by its lead; open decisions by the project lead."""
    lead = source.managers or tr(language, "the project lead")
    codes: dict[str, list[str]] = {}
    for request in source.open_requests:
        codes.setdefault(source.client or lead, []).append(request.code)
    for decision, _ in source.decisions:
        codes.setdefault(lead, []).append(decision.code)
    parts = [
        tr(
            language,
            "Needed from {who}: a decision on {codes}.",
            who=who,
            codes=listed(mine, language),
        )
        for who, mine in codes.items()
    ]
    return " ".join(parts) or tr(language, "Nothing is needed from anyone at the moment.")


def _requests_to_decide(source: ProjectSource, language: str) -> str:
    waiting = [r.code for r in source.open_requests]
    if not waiting:
        return tr(language, "No change request waits for a decision.")
    return tr(
        language,
        "{n} change request still needs a decision: {codes}."
        if len(waiting) == 1
        else "{n} change requests still need a decision: {codes}.",
        n=len(waiting),
        codes=listed(waiting, language),
    )


# --- parts of a chapter -----------------------------------------------------------------------


def _figures(source: ProjectSource, language: str) -> list[DocFigure]:
    """Tasks, milestones and the days to the next date."""
    delivery, late, today = source.health.delivery, source.late, roadmap.today()
    out = [
        DocFigure(
            value=f"{delivery.completed} / {delivery.total}",
            label=tr(language, "No tasks are recorded")
            if source.progress is None
            else tr(
                language,
                "Tasks done · {percent} %, {late} overdue, {blocked} blocked",
                percent=source.progress,
                late=delivery.past_due,
                blocked=delivery.on_hold,
            ),
        ),
        DocFigure(
            value=f"{sum(m.done for m in source.plan.milestones)} / {len(source.plan.milestones)}",
            label=tr(language, "Milestones reached · {n} overdue", n=len(late))
            if late
            else tr(language, "Milestones reached · none past its due date")
            if source.plan.milestones
            else tr(language, "No milestones are recorded"),
        ),
    ]
    end = source.project.target_end_date
    if source.ahead:
        first = source.ahead[0]
        due = first.due_date
        text = "To {code} · due {day}" if due >= today else "Since {code} was due · {day}"
        label = tr(language, text, code=first.code, day=day(due, language))
    elif end:
        due = end
        text = "To the target end · {day}" if due >= today else "Since the target end · {day}"
        label = tr(language, text, day=day(due, language))
    else:
        return out
    days = count(language, abs((due - today).days), "{n} day", "{n} days")
    return [*out, DocFigure(value=days, label=label)]


def _table(
    language: str,
    caption: str,
    columns: list[str],
    rows: list[list[str]],
    *,
    empty: str,
    text: str | None = None,
) -> DocTable:
    """With its headings in the report's language, or one sentence when it is empty."""
    return DocTable(
        caption=tr(language, caption),
        text=" ".join(p for p in (text, None if rows else tr(language, empty)) if p) or None,
        columns=[tr(language, c) for c in columns] if rows else [],
        rows=rows,
    )


def health_signals(source: ProjectSource, language: str) -> list[tuple[HealthLevel, list[str]]]:
    """One row per signal: name, state and detail. The state is the health rule's own: the worst
    level among the reasons that belong to the signal."""
    report = source.health
    codes = HealthReasonCode
    given = {r.code: r for r in report.overall.reasons}
    schedule, delivery, client = report.schedule, report.delivery, report.client

    def words(value: str) -> str:
        return tr(language, sentence(value.replace("_", " ")))

    if schedule.overall_progress is None:
        progress = tr(language, "Progress is not recorded")
    elif schedule.planned_progress is None:
        progress = tr(
            language,
            "Milestones {done} done, planned progress is not recorded",
            done=f"{schedule.overall_progress}%",
        )
    else:
        progress = tr(
            language,
            "Milestones {done} done, {planned} planned by today",
            done=f"{schedule.overall_progress}%",
            planned=f"{schedule.planned_progress}%",
        )
    late = given.get(codes.MILESTONE_LATE)
    stale = tr(language, "Status is out of date")
    rag = codes.RAG_RED if codes.RAG_RED in given else codes.RAG_AMBER
    signals: list[tuple[str, tuple[HealthReasonCode, ...], str]] = [
        ("Plan", (codes.BEHIND_PLAN,), progress),
        (
            "Milestones",
            (codes.MILESTONE_LATE,),
            tr(language, "Overdue: {codes}", codes=late.detail or "")
            if late
            else tr(language, "None overdue"),
        ),
        (
            "Tasks",
            (codes.TASKS_PAST_DUE,),
            tr(
                language,
                "{open} open, {late} past due, {hold} on hold",
                open=delivery.open,
                late=delivery.past_due,
                hold=delivery.on_hold,
            ),
        ),
        (
            "Blockers",
            (codes.BLOCKER, codes.BLOCKER_TO_DISCUSS, codes.BLOCKER_STATUS_STALE),
            ". ".join(
                p
                for p in (
                    words(client.blocker_status.value),
                    client.blocker_note,
                    stale if codes.BLOCKER_STATUS_STALE in given else None,
                )
                if p
            ),
        ),
        (
            "Team",
            (codes.NO_DEVELOPER,),
            tr(
                language,
                "No developer is assigned" if codes.NO_DEVELOPER in given else "Nothing to flag",
            ),
        ),
        (
            "Management attention",
            (codes.ATTENTION_ITEMS_OPEN,),
            ". ".join(
                [tr(language, "{n} open", n=client.attention_open)]
                + [a.text for a in client.attention_items]
            ),
        ),
        (
            "Latest status report",
            (codes.RAG_RED, codes.RAG_AMBER),
            tr(language, "Red" if rag is codes.RAG_RED else "Amber")
            if rag in given
            else tr(language, "Nothing to flag"),
        ),
    ]
    if client.has_client:
        signals.insert(
            5,
            (
                "Client",
                (codes.CLIENT_AT_RISK, codes.CLIENT_STATUS_STALE),
                ". ".join(
                    p
                    for p in (
                        words(client.status.value),
                        client.reason,
                        stale if codes.CLIENT_STATUS_STALE in given else None,
                    )
                    if p
                ),
            ),
        )
    order = [HealthLevel.ON_TRACK, HealthLevel.NEEDS_ATTENTION, HealthLevel.NEEDS_INTERVENTION]
    out = []
    for name, mine, detail in signals:
        level = max(
            (given[c].level for c in mine if c in given),
            key=order.index,
            default=HealthLevel.ON_TRACK,
        )
        out.append((level, [tr(language, name), tr(language, LEVEL[level]), detail]))
    return out


def _state(milestone: MilestoneOut, language: str) -> str:
    if milestone.done:
        return "✓"
    if milestone.state is MilestoneState.LATE:
        return tr(language, "Overdue")
    value = milestone.state.value
    return tr(language, builder.MILESTONE_STATE.get(value, sentence(value.replace("_", " "))))


def _request_status(request: ChangeRequest, language: str) -> str:
    return tr(language, REQUEST_STATUS.get(request.status, request.status))


def _impact(text: str, language: str) -> str:
    """ "+3 days" in the report's language."""
    if language != "de" or " " not in text:
        return text
    number, unit = text.split(" ", 1)
    names = {
        "day": "Tag",
        "days": "Tage",
        "week": "Woche",
        "weeks": "Wochen",
        "hour": "Stunde",
        "hours": "Stunden",
        "month": "Monat",
        "months": "Monate",
    }
    return f"{number} {names.get(unit, unit)}"


def _owner(name: str | None, language: str) -> str:
    return name or tr(language, "Not assigned")


def _done_card(source: ProjectSource, language: str) -> str:
    done = [m for m in source.plan.milestones if m.done][-CARD_MILESTONES:]
    delivery = source.health.delivery
    return " ".join(
        p
        for p in (
            f"{'; '.join(_name(m) for m in done)}." if done else "",
            tr(language, "Completed tasks: {n}.", n=delivery.completed),
        )
        if p
    )


def _open_card(source: ProjectSource, language: str) -> DocCard:
    delivery = source.health.delivery
    decisions = [d.code for d, _ in source.decisions]
    requests = [r.code for r in source.open_requests]
    late = [m.code for m in source.late]
    n = len(decisions) + len(requests) + len(late) + delivery.past_due
    parts = [
        tr(language, text, codes=listed(codes, language))
        for text, codes in (
            ("Decisions: {codes}.", decisions),
            ("Change requests: {codes}.", requests),
            ("Overdue milestones: {codes}.", late),
        )
        if codes
    ]
    if delivery.past_due:
        parts.append(tr(language, "Overdue tasks: {n}.", n=delivery.past_due))
    return DocCard(
        heading=count(language, n, "Open – {n} point to settle", "Open – {n} points to settle")
        if n
        else tr(language, "Open – nothing to settle"),
        text=" ".join(parts)
        or tr(language, "No decision, change request or overdue item is open."),
    )


def _milestone_table(source: ProjectSource, language: str) -> DocTable:
    return _table(
        language,
        "Milestones",
        ["Milestone", "Due", "State"],
        [
            [_name(m), day(m.due_date, language), _state(m, language)]
            for m in source.plan.milestones
        ],
        empty="No milestones are recorded.",
    )


async def _status(
    session: AsyncSession,
    source: ProjectSource,
    language: str,
    start: date | None,
    end: date | None,
) -> list[DocChapter]:
    week = None
    if start and end:
        done = await builder.completed_this_week(session, source.project.id, start, end)
        week = tr(
            language,
            "Tasks completed from {start} to {end}: {n}.",
            start=day(start, language),
            end=day(end, language),
            n=done.value,
        )
    reached = sum(m.done for m in source.plan.milestones)
    approved = sum(r.status == "approved" for r in source.requests)
    waiting = len(source.open_requests)
    if not source.requests:
        scope = tr(language, "No change requests are recorded.")
    elif approved:
        text = (
            "{n} change request approved, {open} still open."
            if approved == 1
            else "{n} change requests approved, {open} still open."
        )
        scope = tr(language, text, n=approved, open=waiting)
    elif waiting:
        one, many = "{n} change request still open.", "{n} change requests still open."
        scope = count(language, waiting, one, many)
    else:
        scope = tr(language, "No open change requests.")
    signals = health_signals(source, language)
    flagged = sum(level is not HealthLevel.ON_TRACK for level, _ in signals)
    health = (
        tr(
            language,
            "{n} of {total} health signals needs attention."
            if flagged == 1
            else "{n} of {total} health signals need attention.",
            n=flagged,
            total=len(signals),
        )
        if flagged
        else tr(language, "No health signal needs attention.")
    )
    decisions = (
        count(language, len(source.decisions), "{n} decision is open.", "{n} decisions are open.")
        if source.decisions
        else tr(language, "No decision is open.")
    )
    return [
        DocChapter(
            kicker=tr(language, "Status"),
            title=f"{_verdict(source, language)} {_reached(source, language)}",
            intro=" ".join(
                p
                for p in (_reasons(source, language), _phase_sentence(source, language), week)
                if p
            )
            or None,
            cards=[
                DocCard(
                    heading=count(
                        language,
                        reached,
                        "Done – {n} milestone reached",
                        "Done – {n} milestones reached",
                    )
                    if reached
                    else tr(language, "Done – no milestone reached yet"),
                    text=_done_card(source, language),
                ),
                _open_card(source, language),
            ],
            figures=_figures(source, language),
            takeaway=_next_milestone(source, language),
        ),
        DocChapter(
            kicker=tr(language, "Milestones and scope"),
            title=f"{_reached(source, language)} {scope}",
            intro=_overdue_milestones(source, language) if source.plan.milestones else None,
            tables=[
                _milestone_table(source, language),
                _table(
                    language,
                    "Change requests",
                    ["Code", "Change request", "Status"],
                    [[r.code, r.title, _request_status(r, language)] for r in source.requests],
                    empty="No change requests are recorded.",
                ),
            ],
            takeaway=_requests_to_decide(source, language),
        ),
        DocChapter(
            kicker=tr(language, "Health and decisions"),
            title=f"{health} {decisions}",
            tables=[
                _table(
                    language,
                    "Health signals",
                    ["Signal", "Detail", "State"],
                    [[name, detail, level] for _, (name, level, detail) in signals],
                    empty="Nothing to flag",
                ),
                _table(
                    language,
                    "Open decisions",
                    ["Decision", "Owner", "Due"],
                    [
                        [
                            f"{d.code} · {d.title}",
                            _owner(owner, language),
                            day(d.due_date, language),
                        ]
                        for d, owner in source.decisions
                    ],
                    empty="No open decisions.",
                ),
            ],
            takeaway=_needed(source, language),
        ),
    ]


def _milestones(
    source: ProjectSource,
    language: str,
    start: date | None,
    end: date | None,
    filters: ReportFilters,
) -> list[DocChapter]:
    every = source.plan.milestones
    today = roadmap.today()
    shown = [
        m
        for m in every
        if (
            start is None
            or end is None
            or builder.milestone_in_period(
                m.due_date,
                m.original_due_date or m.due_date,
                m.completed_at.date() if m.completed_at else None,
                start,
                end,
            )
        )
        and (
            not filters.milestone_states
            or builder._milestone_group(m.state.value, m.done, m.due_date, today)
            in filters.milestone_states
        )
    ]
    narrowed = bool(filters.milestone_states or start)
    phases = {phase.id: phase.name for phase, _, _ in source.plan.phases}
    completed = sum(out.status is PhaseStatus.COMPLETED for _, out, _ in source.plan.phases)
    return [
        DocChapter(
            kicker=tr(language, "Milestones"),
            title=" ".join(
                [_reached(source, language)]
                + ([_overdue_milestones(source, language)] if every else [])
            ),
            intro=_narrowed_to(start, end, filters, language),
            figures=_figures(source, language),
            tables=[
                _table(
                    language,
                    "Selected milestones" if narrowed else "All milestones",
                    ["Milestone", "Phase", "Due", "Acceptance criterion", "State"],
                    [
                        [
                            _name(m),
                            (phases.get(m.phase_id) if m.phase_id else None)
                            or tr(language, "No phase"),
                            day(m.due_date, language),
                            m.completion_criteria or tr(language, "Not recorded"),
                            _state(m, language),
                        ]
                        for m in shown
                    ],
                    empty="No milestones match this period and filter."
                    if every
                    else "No milestones are recorded.",
                )
            ],
            takeaway=_next_milestone(source, language),
        ),
        DocChapter(
            kicker=tr(language, "Phases"),
            title=tr(
                language,
                "{done} of {total} phases completed.",
                done=completed,
                total=len(source.plan.phases),
            )
            if source.plan.phases
            else tr(language, "No phases are recorded."),
            tables=[
                _table(
                    language,
                    "Phase plan",
                    ["Phase", "Start", "End", "Progress"],
                    [
                        [
                            phase.name,
                            day(phase.start_date, language),
                            day(phase.end_date, language),
                            tr(language, "Not recorded")
                            if out.progress is None
                            else f"{out.progress} %",
                        ]
                        for phase, out, _ in source.plan.phases
                    ],
                    empty="No phases are recorded.",
                )
            ],
            takeaway=_phase_sentence(source, language) or _totals(source, language),
        ),
    ]


def _narrowed_to(
    start: date | None, end: date | None, filters: ReportFilters, language: str
) -> str | None:
    parts = []
    if start and end:
        parts.append(
            tr(
                language,
                "Reporting period: {start} to {end}.",
                start=day(start, language),
                end=day(end, language),
            )
        )
    if filters.milestone_states:
        words = {"reached": "Done", "ahead": "Planned", "late": "Late"}
        chosen = ", ".join(tr(language, words[s.value]) for s in filters.milestone_states)
        parts.append(f"{tr(language, 'State')}: {chosen}.")
    return " ".join(parts) or None


def _steering(source: ProjectSource, language: str) -> list[DocChapter]:
    """For management: one content page."""
    lead = source.managers
    needed = [
        [f"{d.code} · {d.title}", tr(language, "Decision"), _owner(owner, language)]
        for d, owner in source.decisions
    ] + [
        [
            f"{r.code} · {r.title}",
            f"{tr(language, 'Change request')}, {_request_status(r, language)}",
            # Who decides: the client on a client project, else the project lead.
            _owner(source.client or lead, language),
        ]
        for r in source.open_requests
    ]
    flagged = [
        f"{name}: {detail}"
        for level, (name, _, detail) in health_signals(source, language)
        if level is not HealthLevel.ON_TRACK
    ]
    ahead = [
        f"{_name(m)}, {tr(language, 'due {day}', day=day(m.due_date, language))}"
        for m in source.ahead[:NEXT_MILESTONES]
    ]
    wanted = (
        count(language, len(needed), "{n} decision is needed.", "{n} decisions are needed.")
        if needed
        else tr(language, "No decision is needed.")
    )
    return [
        DocChapter(
            kicker=tr(language, "Decisions needed"),
            title=f"{_verdict(source, language)} {wanted}",
            intro=_reasons(source, language) or None,
            cards=[
                DocCard(
                    heading=tr(language, "What needs attention"),
                    text=shorten(f"{'. '.join(flagged)}.", 40)
                    if flagged
                    else tr(language, "Nothing needs attention."),
                ),
                DocCard(
                    heading=tr(language, "Coming up"),
                    text=f"{'; '.join(ahead)}."
                    if ahead
                    else tr(language, "No milestones are left."),
                ),
            ],
            figures=_figures(source, language),
            tables=[
                _table(
                    language,
                    "Decisions needed",
                    ["Decision needed", "Type", "Owner"],
                    needed,
                    empty="No decisions are needed.",
                )
            ],
            takeaway=_needed(source, language),
            one_page=True,
        )
    ]


# --- Tasks, Change requests and reports from before the Borek page ------------------------------


def _cell(value: str, language: str) -> str:
    """A cell of a stored table: dates and known words in the report's language."""
    try:
        return day(date.fromisoformat(value), language) if len(value) == 10 else tr(language, value)
    except ValueError:
        return tr(language, value)


def _stored_table(table: Table, language: str) -> DocTable:
    """Names people typed (first column, workflow statuses) are never translated."""
    typed = {0} | {
        i
        for i, c in enumerate(table.columns)
        if c in ("Assignee", "Submitted by", "Deliverable")
        or (c == "Status" and table.key == "tasks")
    }
    rows = [
        [
            (tr(language, v) if v == "Unassigned" else v)
            if i in typed
            else _impact(_cell(v, language), language)
            if table.columns[i] == "Schedule impact"
            else _cell(v, language)
            for i, v in enumerate(row)
        ]
        for row in table.rows
    ]
    return _table(
        language,
        table.heading,
        table.columns,
        rows,
        empty="Nothing in this reporting period.",
        text=tr(language, "Showing {n} of {total} rows.", n=len(rows), total=table.total_rows)
        if table.total_rows > len(rows)
        else None,
    )


def stored_tables(content: ReportContent, language: str) -> list[DocTable]:
    """The parts of a stored report, whatever its type, one under the other."""
    out: list[DocTable] = []
    if facts := [[tr(language, f.label), f.value or "–"] for f in content.facts]:
        out.append(DocTable(caption=tr(language, "Overview"), columns=["", ""], rows=facts))
    if counts := [[d.label, str(d.count)] for d in content.distribution if d.count]:
        out.append(DocTable(caption=tr(language, "Tasks by status"), columns=["", ""], rows=counts))
    for part in content.sections:
        rows = [[f.label, f.value] for f in part.facts]
        out.append(
            DocTable(
                caption=f"{part.title} · {part.status}" if part.status else part.title,
                text=part.note or (None if rows or part.table else "Nothing to report"),
                columns=["", ""] if rows else [],
                rows=rows,
            )
        )
        if part.table and part.table.rows:
            out.append(DocTable(columns=part.table.columns, rows=part.table.rows))
    for written in content.written:
        table = written.table
        out.append(
            DocTable(
                caption=written.heading,
                text=written.text or None,
                columns=table.columns if table else [],
                rows=table.rows if table else [],
            )
        )
    return out + [_stored_table(t, language) for t in content.tables]


def _list_message(kind: ReportKind, content: ReportContent, language: str) -> str:
    count = {k.key: k.value for k in content.kpis}
    if kind == ReportKind.TASKS:
        return tr(
            language,
            "Completed: {done} of {total} tasks. Overdue: {late}.",
            done=count["completed"],
            total=count["total"],
            late=count["overdue"],
        )
    return tr(
        language,
        "Open: {open} of {total} change requests. Accepted: {approved}. Declined: {declined}.",
        open=count["open"],
        total=count["total"],
        approved=count["approved"],
        declined=count["declined"],
    )


async def build_document(
    session: AsyncSession,
    user: User,
    project: Project,
    kind: ReportKind,
    language: ReportLanguage,
    start: date | None,
    end: date | None,
    filters: ReportFilters,
    content: ReportContent,
) -> ReportDocument:
    """The pages of a team report that is not written by AI. `content` holds the type's own rows
    (tasks, change requests)."""
    source = await read_project(session, user, project)
    if kind == ReportKind.PROJECT_STATUS:
        chapters = await _status(session, source, language, start, end)
    elif kind == ReportKind.MILESTONES:
        chapters = _milestones(source, language, start, end, filters)
    elif kind == ReportKind.STEERING:
        chapters = _steering(source, language)
    else:
        lists = {ReportKind.TASKS: "Tasks", ReportKind.CHANGE_REQUESTS: "Change requests"}
        chapters = [
            DocChapter(
                kicker=tr(language, lists.get(kind, "Report")),
                title=_list_message(kind, content, language)
                if kind in lists
                else f"{_verdict(source, language)} {_reached(source, language)}",
                intro=_narrowed_to(start, end, ReportFilters(), language)
                if kind in lists
                else None,
                figures=_figures(source, language),
                tables=stored_tables(content, language),
                takeaway=_next_milestone(source, language),
            )
        ]
    return with_source(source, language, kind, chapters)


def with_source(
    source: ProjectSource,
    language: ReportLanguage,
    kind: ReportKind,
    chapters: Sequence[DocChapter],
    *,
    for_client: bool = False,
) -> ReportDocument:
    """The report with everything around its chapters. `for_client`: nothing on it comes from what
    the client may not see."""
    subtitle = {
        ReportKind.PROJECT_STATUS: "Project status as of {day}{client}.",
        ReportKind.MILESTONES: "Milestones and phases as of {day}{client}.",
        ReportKind.STEERING: "Summary for management as of {day}{client}.",
    }.get(kind, "Project data as of {day}{client}.")
    today = roadmap.today()
    return ReportDocument(
        language=language,
        client=source.client,
        as_of=today,
        project_manager=source.managers,
        subtitle=tr(
            language,
            subtitle,
            day=long_day(today, language),
            client=tr(language, " for {client}", client=source.client) if source.client else "",
        ),
        cover_columns=_cover_columns(source, language, for_client=for_client),
        in_short=[]
        if for_client
        else [
            f"{_verdict(source, language)} {_overdue_milestones(source, language)}",
            _totals(source, language),
            tr(
                language,
                "Decisions needed: {codes}.",
                codes=listed(_to_decide(source), language),
            )
            if _to_decide(source)
            else tr(language, "Nothing is needed from anyone at the moment."),
        ],
        chapters=list(chapters),
        conclusion=DocConclusion(
            headline=tr(language, "Status as of {day}", day=day(today, language))
        )
        if for_client
        else _conclusion(source, language),
    )


def _cover_columns(source: ProjectSource, language: str, *, for_client: bool) -> list[DocCard]:
    project = source.project
    phases = [p for p, _, _ in source.plan.phases if p.client_visible or not for_client]
    phase = _phase(source)
    if phase and for_client and not phase.client_visible:
        phase = None
    dates = tr(
        language,
        "{start} to {end}",
        start=day(project.start_date, language),
        end=day(project.target_end_date, language),
    )
    status = phase.name if phase else ""
    if not status and not for_client:
        status = tr(language, LEVEL[source.health.overall.level])
    people = source.team[:ON_COVER]
    if len(source.team) > ON_COVER:
        people = [*people, tr(language, "{n} more", n=len(source.team) - ON_COVER)]
    if for_client:
        people = [source.managers] if source.managers else []
    return [
        DocCard(
            heading=tr(language, "Project"),
            text=" · ".join(
                [dates]
                + ([count(language, len(phases), "{n} phase", "{n} phases")] if phases else [])
            ),
        ),
        DocCard(heading=tr(language, "Status"), text=status or tr(language, "Not recorded")),
        DocCard(
            heading=tr(language, "Team"),
            text=" · ".join(people) or tr(language, "Not recorded"),
        ),
    ]


def _conclusion(source: ProjectSource, language: str) -> DocConclusion:
    waiting = _to_decide(source)
    if source.ahead:
        first = source.ahead[0]
        due = long_day(first.due_date, language)
        late = first.state is MilestoneState.LATE
        headline = tr(
            language,
            "Next: {name}, overdue since {day}" if late else "Next: {name}, due on {day}",
            name=first.name,
            day=due,
        )
        closing = (
            tr(language, "Finish {code}, it is overdue.", code=first.code)
            if late
            else tr(language, "Reach {code} by {day}.", code=first.code, day=due)
        )
    elif source.plan.milestones:
        headline = tr(language, "All milestones are reached")
        closing = tr(language, "Review the result and close the project.")
    else:
        headline = tr(language, "No milestones are recorded")
        closing = tr(language, "Add the milestones to the project plan.")
    return DocConclusion(
        headline=headline,
        summary=" ".join(
            p for p in (_verdict(source, language), _phase_sentence(source, language)) if p
        ),
        ask=_needed(source, language),
        closing_line=tr(language, "Decide on {codes}.", codes=listed(waiting, language, 3))
        if waiting
        else closing,
    )


# --- the page -------------------------------------------------------------------------------------


def default_title(kind: ReportKind, language: str, period_kind: str | None = None) -> str:
    if kind == ReportKind.PROJECT_STATUS and period_kind == "weekly":
        return tr(language, WEEKLY)
    return tr(language, REPORT_TYPE[kind])


def _is_default(title: str) -> bool:
    names = set(REPORT_TYPE.values()) | set(builder.DEFAULT_TITLES.values())
    names |= {WEEKLY, "Project status report", "Weekly project status report"}
    return title in names | {DE[n] for n in names if n in DE}


def review_note(prompt: str, reviewer: str | None, language: str) -> str:
    """Names a person only when that person confirmed the report."""
    return " ".join(
        [
            tr(
                language,
                "Written by AI from the Borek Flow project data on request: “{request}”.",
                request=" ".join(prompt.split()),
            ),
            tr(language, "Reviewed by {name} before sharing.", name=reviewer)
            if reviewer
            else tr(language, "Not reviewed yet."),
        ]
    )


def page_of(
    report: ProjectReport,
    content: ReportContent,
    *,
    project_name: str,
    client_name: str | None,
    prompt: str | None,
    reviewer: str | None,
) -> BorekDocument:
    """The report as one Borek document. Reports from before these pages existed show what was
    stored then in one chapter, without sentences nobody wrote."""
    kind = ReportKind(report.kind)
    saved = content.document
    language = saved.language.value if saved else "en"
    as_of = saved.as_of if saved else report.generated_at.date()
    report_type = default_title(kind, language, report.period_kind)
    client = (saved.client if saved else client_name) or tr(language, "Internal project")
    if saved is None:
        when = tr(language, "Status as of {day}", day=long_day(as_of, language))
        saved = ReportDocument(
            client=client_name,
            as_of=as_of,
            project_manager=None,
            subtitle=f"{when}.",
            cover_columns=[],
            in_short=[],
            chapters=[
                DocChapter(
                    kicker=tr(language, "Report"),
                    title=f"{when}.",
                    tables=[
                        DocTable(columns=["", ""], rows=[[k.label, k.value] for k in content.kpis]),
                        *stored_tables(content, language),
                    ],
                )
            ],
            conclusion=DocConclusion(headline=when),
        )
    chapters = list(saved.chapters)
    if report.summary and chapters:
        text = DocTable(caption=tr(language, "Summary"), text=report.summary)
        chapters[0] = chapters[0].model_copy(update={"tables": [text, *chapters[0].tables]})
    return BorekDocument(
        language="de" if language == "de" else "en",
        report_type=report_type,
        title=f"{project_name} {report_type if language == 'de' else report_type.title()}"
        if _is_default(report.title)
        else report.title,
        subtitle=saved.subtitle,
        cover_columns=saved.cover_columns,
        in_short=saved.in_short,
        basis=tr(
            language,
            "Figures from Borek Flow as of {day}. "
            "Progress counts done tasks against all tasks of the project.",
            day=long_day(as_of, language),
        ),
        project=project_name,
        client=client,
        manager=saved.project_manager or tr(language, "Not recorded"),
        chapters=chapters,
        conclusion=saved.conclusion,
        note=review_note(prompt, reviewer, language) if prompt else None,
        month=f"{as_of:%m / %Y}",
    )
