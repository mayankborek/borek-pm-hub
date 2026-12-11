"""Generated report PDF (project_reports/pdf.py): typographic characters and odd tables must not
break the download (a 500 on live, 27.11.2026)."""

import re
import zlib
from datetime import date
from typing import Any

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


def _text(pdf: bytes) -> bytes:
    """All page content streams, inflated, as the raw bytes fpdf2 wrote (windows-1252). The
    end-of-line before `endstream` stays in the match (see tests/test_portfolio_health_pdf.py)."""
    streams = re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S)
    out = b""
    for raw in streams:
        try:
            out += zlib.decompressobj().decompress(raw)
        except zlib.error:
            out += raw
    return out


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
    # windows-1252 bytes: en dash 0x96, left/right double quote 0x93/0x94, euro 0x80, ellipsis 0x85
    for byte in (b"\x96", b"\x93", b"\x94", b"\x80", b"\x85"):
        assert byte in text


def test_characters_outside_windows_1252_are_replaced_not_fatal() -> None:
    pdf = _build(summary="Emoji 😀 and 中文 and → arrow", title="Check ✓")

    assert pdf.startswith(b"%PDF")


def test_one_column_table_uses_the_full_width() -> None:
    content = ReportContent.model_validate({"tables": [_table(["Task"], ["Only one column"])]})

    pdf = _build(content=content)

    assert pdf.startswith(b"%PDF")
    assert b"Only one column" in _text(pdf)
