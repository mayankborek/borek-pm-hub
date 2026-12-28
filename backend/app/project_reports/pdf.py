"""A generated report as an A4 PDF in the Borek template (`app.common.borek_pdf`): the flat
Indigo cover (type, title, project, period, who prepared it), then the KPI tiles, the status
distribution, the facts, the expert summary, the sections (Project status: the six sections of
the Project Health report) and the tables. The footer carries the Borek line and the page."""

from datetime import date

from app.common.borek_pdf import BorekPdf, clean
from app.portfolio_health.report_pdf import draw_sections
from app.project_reports.schemas import ReportContent

DATE = "%d.%m.%Y"


def _day(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime(DATE)
    except ValueError:
        return iso


# Share of the page width per column for the tables that carry long text; others are even.
COLUMN_SHARE = {
    "Milestone": 0.22,
    "Task": 0.28,
    "Status": 0.12,
    "Deliverable": 0.16,
    "Assignee": 0.14,
    "Priority": 0.09,
    "Due": 0.1,
}


def _widths(pdf: BorekPdf, columns: list[str]) -> list[float] | None:
    """Wider columns for the text ones in the milestone and task tables; None = the default."""
    if not {"Deliverable", "Priority"} & set(columns):
        return None
    fixed = sum(COLUMN_SHARE.get(c, 0) for c in columns)
    rest = [c for c in columns if c not in COLUMN_SHARE]
    other = (1 - fixed) / len(rest) if rest else 0
    if fixed > 1 or (rest and other < 0.05):
        return None
    shares = [COLUMN_SHARE.get(c, other) for c in columns]
    total = sum(shares)
    return [pdf.width * s / total for s in shares]


def build_pdf(
    *,
    project_name: str,
    project_code: str,
    title: str,
    client_name: str | None,
    period: str,
    prepared_by: str,
    generated_on: date,
    audience: str,
    summary: str | None,
    summary_heading: str = "Expert summary",
    content: ReportContent,
    kicker: str = "Project report",
    date_columns: frozenset[str] = frozenset(
        {"Due", "Baseline", "Forecast", "Reached", "Raised", "Decided", "Submitted"}
    ),
) -> bytes:
    pdf = BorekPdf()
    pdf.set_title(clean(f"{project_name} - {title}"))
    pdf.set_author("Borek Flow")
    pdf.cover(
        kicker=kicker,
        title=title,
        project=f"{project_name} · {project_code}",
        details=[
            ("Client", client_name or "Internal project"),
            ("Reporting period", period),
            ("Prepared by", prepared_by),
            ("Generated", f"{generated_on:{DATE}}"),
            ("Shared with", audience),
        ],
    )

    pdf.kpis([(k.label, k.value) for k in content.kpis])
    if content.kpis:
        pdf.ln(2)

    if content.distribution:
        pdf.heading("Status distribution")
        pdf.bars([(d.label, d.count) for d in content.distribution])

    if content.facts:
        pdf.heading("Project status")
        pdf.facts([(f.label, f.value or "-") for f in content.facts])

    if summary:
        pdf.heading(summary_heading)
        pdf.paragraph(summary)

    draw_sections(pdf, content.sections)

    for part in content.written:
        pdf.heading(part.heading)
        pdf.paragraph(part.text)
        if part.table:
            pdf.ln(2)
            pdf.table(part.table.columns, part.table.rows)

    for table in content.tables:
        pdf.heading(table.heading)
        rows = [
            [
                _day(value) if column in date_columns and value else value
                for column, value in zip(table.columns, row, strict=True)
            ]
            for row in table.rows
        ]
        note = (
            f"Showing {len(table.rows)} of {table.total_rows} rows."
            if table.total_rows > len(table.rows)
            else None
        )
        if rows:
            pdf.table(table.columns, rows, widths=_widths(pdf, table.columns), note=note)
        else:
            pdf.muted("Nothing in this reporting period.")
    return bytes(pdf.output())
