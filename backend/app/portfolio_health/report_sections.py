"""The Project Health report as ordered, ready-to-draw sections. The PDF of the report and the
"Project status" report both draw these, so the structure, the order, the numbers and the status
colours are the screen's (`ProjectHealthReportOut`)."""

from datetime import date

from app.portfolio_health.report_schemas import (
    ProjectHealthReportOut,
    Rag,
    ReportSection,
    SectionFact,
    SectionTable,
)

RAG_LABELS = {Rag.GREEN: "Green", Rag.AMBER: "Amber", Rag.RED: "Red"}
CLIENT_COLOURS = {"happy": "green", "neutral": "neutral", "at_risk": "red", "unknown": "neutral"}


def _day(value: date | None) -> str:
    return value.strftime("%d.%m.%Y") if value else "-"


def _pct(value: int | None) -> str:
    return "No progress to show yet" if value is None else f"{value}%"


def _words(value: object) -> str:
    text = str(getattr(value, "value", value)).replace("_", " ")
    return text[:1].upper() + text[1:]


def sections(report: ProjectHealthReportOut) -> list[ReportSection]:
    o, s, sc, d, r, c = (
        report.overall,
        report.schedule,
        report.scope,
        report.delivery,
        report.risks,
        report.client,
    )
    rag = o.rag.value
    schedule = [
        SectionFact(label="Overall progress", value=_pct(s.overall_progress)),
        SectionFact(
            label="Planned by today",
            value="-" if s.planned_progress is None else f"{s.planned_progress}%",
        ),
        SectionFact(label="Late milestones", value=str(s.late_milestones)),
    ]
    out = [
        ReportSection(
            key="overall",
            title="Overall health",
            colour=rag,
            status=RAG_LABELS[o.rag],
            facts=[
                SectionFact(label="Health", value=RAG_LABELS[o.rag], colour=rag),
                SectionFact(label="Reporting date", value=_day(o.reporting_date)),
                SectionFact(label="Reason", value=o.reason),
            ],
        ),
        ReportSection(
            key="schedule",
            title="Schedule",
            facts=schedule,
            table=SectionTable(
                columns=["Phase / milestone", "Status", "Progress / due"],
                rows=[[p.name, _words(p.status), _pct(p.progress)] for p in s.phases]
                + [
                    [f"{m.code} {m.name}", f"Next milestone ({_words(m.state)})", _day(m.due_date)]
                    for m in s.next_milestones
                ],
            ),
        ),
        ReportSection(
            key="scope",
            title="Scope",
            facts=[
                SectionFact(label="Open change requests", value=str(sc.open_change_requests)),
                SectionFact(label="Not assessed yet", value=str(sc.not_assessed)),
            ]
            if sc.open_change_requests
            else [],
            table=SectionTable(
                columns=["Change request", "Status", "Size", "Schedule impact"],
                rows=[
                    [
                        f"{i.code} {i.title}",
                        _words(i.status),
                        i.size or "-",
                        i.schedule_impact or "Not assessed",
                    ]
                    for i in sc.items
                ],
            )
            if sc.items
            else None,
        ),
        ReportSection(
            key="delivery",
            title="Delivery",
            facts=[
                SectionFact(label="Open tasks", value=str(d.open)),
                SectionFact(label="On hold", value=str(d.on_hold)),
                SectionFact(label="Past due", value=str(d.past_due)),
                SectionFact(label="Completed", value=f"{d.completed} of {d.total}"),
            ]
            if d.total
            else [],
        ),
        ReportSection(
            key="risks",
            title="Risks and blockers",
            table=SectionTable(
                columns=["Item", "Title", "Owner"],
                rows=[
                    [i.ref, i.title, i.owner.name if i.owner else "Not assigned"] for i in r.items
                ],
            )
            if r.items
            else None,
            note=f"{r.total_open} open in total" if r.total_open > len(r.items) else None,
        ),
        ReportSection(
            key="client",
            title="Client status and management attention",
            facts=[
                SectionFact(
                    label="Client status",
                    value=_words(c.status) if c.has_client else "No client",
                    colour=CLIENT_COLOURS.get(c.status.value) if c.has_client else None,
                ),
                *([SectionFact(label="Reason", value=c.reason)] if c.reason else []),
                SectionFact(label="Team blockers", value=_words(c.blocker_status)),
                *[SectionFact(label="Needs attention", value=a.text) for a in c.attention_items],
            ],
        ),
    ]
    return out
