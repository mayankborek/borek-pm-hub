"""Generated report PDF (project_reports/pdf.py): typographic characters and odd tables must not
break the download (a 500 on live, 27.11.2026)."""

import io
from datetime import date
from typing import Any

from pypdf import PdfReader

from app.project_reports.pdf import build_pdf
from app.project_reports.schemas import ReportContent

TYPOGRAPHIC = "Größe – “quotes” ‘single’ € … • — done"


def _build(**overrides: Any) -> bytes:
    args: dict[str, Any] = {
        "project_name": "TEST External",
        "project_code": "TEX",
        "title": "Weekly status",
        "client_name": "TEST Client org",
        "period": "01.11.2026 - 27.11.2026",
        "prepared_by": "TEST PM",
        "generated_on": date(2026, 11, 27),
        "audience": "Internal",
        "summary": "All good.",
        "content": ReportContent(),
    }
    args.update(overrides)
    return build_pdf(**args)


def _text(pdf: bytes) -> str:
    """The text of every page (the fonts are embedded subsets, so read it back with pypdf)."""
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


def _table(columns: list[str], row: list[str]) -> dict[str, Any]:
    return {"key": "t", "heading": "Tasks", "columns": columns, "rows": [row], "total_rows": 1}


def test_typographic_characters_everywhere_render() -> None:
    content = ReportContent.model_validate(
        {
            "kpis": [{"key": "total", "label": "Größe –", "value": "50 %"}],
            "distribution": [{"label": "Done – ✓", "category": "done", "count": 3}],
            "facts": [{"key": "pm", "label": "PM", "value": TYPOGRAPHIC}],
            "tables": [
                _table(
                    ["Task", "Status", "Assignee", "Due"],
                    [TYPOGRAPHIC, "Done", "Jörg", "2026-11-20"],
                )
            ],
        }
    )
    pdf = _build(
        project_name="Projekt – Größe",
        title=f"Report {TYPOGRAPHIC}",
        client_name="Kunde “GmbH”",
        prepared_by="Jörg Müller",
        summary=TYPOGRAPHIC,
        content=content,
    )

    assert pdf.startswith(b"%PDF")
    text = _text(pdf)
    for word in ("Größe", "“quotes”", "€", "…", "Jörg"):
        assert word in text


def test_characters_outside_windows_1252_are_replaced_not_fatal() -> None:
    pdf = _build(summary="Emoji 😀 and 中文 and → arrow", title="Check ✓")

    assert pdf.startswith(b"%PDF")


def test_one_column_table_uses_the_full_width() -> None:
    content = ReportContent.model_validate({"tables": [_table(["Task"], ["Only one column"])]})

    pdf = _build(content=content)

    assert pdf.startswith(b"%PDF")
    assert "Only one column" in _text(pdf)


def test_the_template_is_inter_with_the_borek_footer_and_no_confidential() -> None:
    content = ReportContent.model_validate(
        {
            "tables": [
                _table(["Task", "Status", "Assignee", "Due"], ["A", "Done", "Jörg", "2026-11-20"])
            ]
        }
    )

    pdf = _build(content=content, kicker="Task report")
    reader = PdfReader(io.BytesIO(pdf))
    fonts = {
        str(font.get("/BaseFont", ""))
        for page in reader.pages
        for font in (page["/Resources"].get("/Font") or {}).values()
        for font in [font.get_object()]
    }
    text = _text(pdf)

    assert fonts and all("Inter" in name for name in fonts)  # Inter only
    assert len(reader.pages) == 2  # the cover, then the report
    assert "Borek Solutions Group · boreksolutions.de" in text
    assert "1 / 2" not in reader.pages[0].extract_text()  # no footer on the cover
    assert "2 / 2" in text
    assert "onfidential" not in text
    assert "TASK REPORT" in reader.pages[0].extract_text()  # the type, on the cover
    assert "20.11.2026" in text  # dates the way the team writes them


def test_a_project_status_report_draws_the_six_health_sections_in_order() -> None:
    def section(key: str, title: str, **extra: Any) -> dict[str, Any]:
        return {"key": key, "title": title, **extra}

    content = ReportContent.model_validate(
        {
            "sections": [
                section(
                    "overall",
                    "Overall health",
                    colour="amber",
                    status="Amber",
                    facts=[{"label": "Health", "value": "Amber", "colour": "amber"}],
                ),
                section("schedule", "Schedule"),
                section("scope", "Scope"),
                section("delivery", "Delivery"),
                section("risks", "Risks and blockers"),
                section("client", "Client status and management attention"),
            ]
        }
    )

    text = _text(_build(content=content, kicker="Project status report"))

    order = [
        text.index(title)
        for title in (
            "Overall health",
            "Schedule",
            "Scope",
            "Delivery",
            "Risks and blockers",
            "Client status and management attention",
        )
    ]
    assert order == sorted(order)
    assert text.count("Nothing to report") == 5  # the empty sections say so


async def test_a_client_never_reads_the_health_reason_or_the_names_of_the_schedule_table() -> None:
    """The client keeps the figures of a Project status report, not the internal assessment and
    not the phases and milestones that were not shared with them."""
    from app.portfolio_health.report_schemas import ReportSection, SectionFact, SectionTable
    from app.project_reports.models import ReportKind
    from app.project_reports.schemas import ReportContent
    from app.project_reports.service import client_view

    content = ReportContent(
        sections=[
            ReportSection(
                key="overall",
                title="Overall health",
                facts=[
                    SectionFact(label="Health", value="Red"),
                    SectionFact(label="Reason", value="Client at risk"),
                ],
            ),
            ReportSection(
                key="schedule",
                title="Schedule",
                facts=[SectionFact(label="Overall progress", value="40%")],
                table=SectionTable(columns=["Phase"], rows=[["Hidden milestone"]]),
            ),
            ReportSection(key="risks", title="Risks"),
        ]
    )

    seen = (await client_view(None, None, ReportKind.PROJECT_STATUS, content)).sections

    assert [s.key for s in seen] == ["overall", "schedule"]
    assert [f.label for f in seen[0].facts] == ["Health"]
    assert seen[1].table is None and seen[1].facts[0].value == "40%"


def test_cover_carries_the_official_logo_not_a_text_placeholder() -> None:
    from app.common.borek_pdf import LOGO_INDIGO, LOGO_WHITE

    for logo in (LOGO_WHITE, LOGO_INDIGO):
        svg = logo.read_text(encoding="utf-8")
        assert svg.lstrip().startswith("<svg") and "<metadata" not in svg
    cover = PdfReader(io.BytesIO(_build())).pages[0].extract_text()
    assert "BOREK" not in cover  # the old placeholder was the word set in bold type
    assert "Weekly status" in cover
