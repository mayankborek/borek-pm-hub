"""The Project Health report of one project as a PDF (CR 5), drawn from the same
`ProjectHealthReportOut` as the screen: the same six sections, in the same order, with the same
numbers and status colours. The Borek template (`app.common.borek_pdf`) does the drawing."""

from datetime import datetime

from app.common.borek_pdf import BorekPdf, clean
from app.portfolio_health.report_schemas import ProjectHealthReportOut, ReportSection
from app.portfolio_health.report_sections import sections as report_sections


def _day(value: object) -> str:
    return value.strftime("%d.%m.%Y") if hasattr(value, "strftime") else "-"


def draw_sections(pdf: BorekPdf, sections: list[ReportSection]) -> None:
    """Each section: heading with its status word, label / value rows, an optional table, and
    "Nothing to report" when it has neither."""
    for section in sections:
        # A card stays whole: when it fits on one page but not below the cursor, it starts on
        # the next page (a card longer than a page splits between rows, never inside one).
        height = 26 + pdf.facts_height([(f.label, f.value) for f in section.facts])
        if section.table:
            height += pdf.table_height(section.table.columns, section.table.rows) + 3
        if section.note:
            height += 6
        if height <= pdf.bottom - pdf.t_margin:
            pdf.ensure(height)
        pdf.heading(
            section.title,
            (section.colour or "neutral", section.status) if section.status else None,
        )
        colours = {f.label: f.colour for f in section.facts if f.colour}
        if section.facts:
            pdf.facts([(f.label, f.value) for f in section.facts], colours)
        if section.table:
            if section.facts:
                pdf.ln(3)
            pdf.table(section.table.columns, section.table.rows)
        if not section.facts and not section.table:
            pdf.muted("Nothing to report")
        if section.note:
            pdf.muted(section.note)


def build_report_pdf(
    report: ProjectHealthReportOut, exported_by: str, exported_at: datetime
) -> bytes:
    pdf = BorekPdf()
    pdf.set_title(clean(f"Project Health {report.code}"))
    pdf.set_author("Borek Flow")
    client = report.client_organisation.name if report.client_organisation else "Internal project"
    details = [
        ("Reporting date", _day(report.overall.reporting_date)),
        ("Client", client),
        ("Exported by", f"{exported_by}, {_day(exported_at)}"),
    ]
    if report.read_only:
        details.append(("Project", f"{report.project_status.capitalize()} (read-only)"))
    pdf.cover(
        kicker="Project Health Report",
        title=report.name,
        project=f"{report.code} · {client}",
        details=details,
    )
    draw_sections(pdf, report_sections(report))
    return bytes(pdf.output())
