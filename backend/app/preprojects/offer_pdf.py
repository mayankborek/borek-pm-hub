"""A created Project Offer as a PDF in the Borek template (CR 2, point 1)."""

from datetime import date, datetime

from app.common.borek_pdf import BorekPdf, clean
from app.preprojects.schemas import OfferForm

DATE = "%d.%m.%Y"


def build_offer_pdf(
    form: OfferForm,
    *,
    number: int,
    reference: str,
    prepared_by: str,
    saved_at: datetime,
    team: list[str],
) -> bytes:
    # Offers saved before 0049 have no project name and code.
    project = [("Project", f"{form.project_name} ({form.project_code})")] * bool(form.project_code)
    pdf = BorekPdf()
    pdf.set_title(clean(f"Project Offer {reference} v{number}"))
    pdf.set_author("Borek Flow")
    pdf.cover(
        kicker="Project Offer",
        title=form.client,
        project=reference,
        details=[
            *project,
            ("Version", str(number)),
            ("Date", saved_at.strftime(DATE)),
            ("Prepared by", prepared_by),
        ],
    )
    if form.summary:
        pdf.heading("Summary")
        pdf.paragraph(form.summary)
    if form.scope:
        pdf.heading("Scope")
        pdf.paragraph(form.scope)
    if team:
        pdf.heading("Team")
        pdf.paragraph(", ".join(team))
    pdf.heading("Phases")
    pdf.table(
        ["Phase", "Start", "End"],
        [[p.name, p.start_date.strftime(DATE), p.end_date.strftime(DATE)] for p in form.phases],
    )
    pdf.heading("Milestones")
    pdf.table(
        ["Milestone", "Phase", "Date", "Deliverable"],
        [
            [m.title, m.phase or "-", _day(m.due_date), m.deliverable or "-"]
            for m in form.milestones
        ],
    )
    return bytes(pdf.output())


def _day(value: date) -> str:
    return value.strftime(DATE)
