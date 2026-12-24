"""Phases and milestones read out of an uploaded offer (CR 2, point 5).

Best effort: the file is text (a PDF, or a Word .docx with paragraphs and tables), so this looks
for lines that start with "Phase" / "Meilenstein" / "Milestone" and carry dates:

    Phase 1: Discovery  01.03.2027 - 31.03.2027
    Milestone: Kick-off completed, 15.03.2027, Deliverable: Kick-off minutes
    | Phase 2 | Build | 01.04.2027 | 30.06.2027 |      (a table row)
    Phase 3: Handover, 1 July 2027 to 16 July 2027      (also 1. Juli 2027)

What it finds is only a proposal: the PM reviews and edits it before anything is created. When
nothing is found the PM fills the phases and milestones in by hand. A legacy .doc cannot be read.

The project-plan import for milestones (RD-04) reads spreadsheet columns and does not exist as a
reusable reader of free text, so it is not used here (checked for CR 2, point 11).
"""

import io
import re
import zipfile
from datetime import date
from xml.etree.ElementTree import Element

from defusedxml.ElementTree import fromstring

from app.preprojects.schemas import (
    MAX_MILESTONES,
    MAX_PHASES,
    OfferForm,
    OfferMilestone,
    OfferPhase,
)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# Month names in English and German, by their first three letters.
_MONTHS = {
    name: number
    for number, names in enumerate(
        ("jan", "feb", "mar mär mrz", "apr", "may mai", "jun", "jul", "aug", "sep", "oct okt")
        + ("nov", "dec dez"),
        start=1,
    )
    for name in names.split()
}
_DATE = re.compile(
    r"(\d{4}-\d{2}-\d{2})|(\d{1,2})[./](\d{1,2})[./](\d{4})"
    rf"|(\d{{1,2}})\.?\s+({'|'.join(_MONTHS)})[a-zä]*\.?\s+(\d{{4}})",
    re.I,
)
_PHASE = re.compile(r"^\W*(phase|phasen|stage|etappe)\b[\s\d.:)\-–—]*", re.I)
_MILESTONE = re.compile(r"^\W*(milestone|meilenstein|ms)\b[\s\d.:)\-–—]*", re.I)
_DELIVERABLE = re.compile(r"\b(deliverable|liefergegenstand|lieferobjekt)\s*[:\-–]\s*(.+)$", re.I)
_RANGE_WORDS = re.compile(r"\b(to|bis|until|from|von|due|fällig|am|on)\b", re.I)
MAX_BYTES_TEXT = 2_000_000


def _dates(line: str) -> list[date]:
    found: list[date] = []
    for iso, d, m, y, day, month, year in _DATE.findall(line):
        try:
            if iso:
                found.append(date.fromisoformat(iso))
            elif month:
                found.append(date(int(year), _MONTHS[month.lower()], int(day)))
            else:
                found.append(date(int(y), int(m), int(d)))
        except ValueError:
            continue
    return found


def _name(line: str, lead: re.Pattern[str]) -> str:
    text = _DELIVERABLE.sub("", line)
    text = lead.sub("", text, count=1)
    text = _DATE.sub(" ", text)
    text = _RANGE_WORDS.sub(" ", text)
    text = re.sub(r"[|;,]+", " ", text)
    text = re.sub(r"\s[-–—]\s", " ", text)
    return " ".join(text.strip(" \t:-–—()").split())[:200]


def lines_of_pdf(data: bytes) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    out: list[str] = []
    for page in reader.pages[:60]:
        out.extend((page.extract_text() or "").splitlines())
    return out


def lines_of_docx(data: bytes) -> list[str]:
    """Paragraphs and table rows (cells joined with " | ") of a .docx, in document order."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.getinfo("word/document.xml").file_size > MAX_BYTES_TEXT * 10:
            return []
        root = fromstring(archive.read("word/document.xml"))

    def text_of(node: Element) -> str:
        return "".join(t.text or "" for t in node.iter(f"{W}t"))

    body = root.find(f"{W}body")
    out: list[str] = []
    if body is None:
        return out
    for child in body:
        if child.tag == f"{W}p":
            out.append(text_of(child))
        elif child.tag == f"{W}tbl":
            for row in child.iter(f"{W}tr"):
                out.append(" | ".join(text_of(cell) for cell in row.findall(f"{W}tc")))
    return out


def lines_of(file_name: str, data: bytes) -> list[str]:
    name = file_name.lower()
    try:
        if name.endswith(".pdf"):
            return lines_of_pdf(data)
        if name.endswith(".docx"):
            return lines_of_docx(data)
    except Exception:  # noqa: BLE001 - a damaged or odd file just yields nothing to review
        return []
    return []


def parse(lines: list[str], client: str = "") -> OfferForm | None:
    """The phases and milestones in `lines`; None when there are none."""
    phases: list[OfferPhase] = []
    milestones: list[OfferMilestone] = []
    for raw in lines:
        line = " ".join(raw.split())
        if not line:
            continue
        days = _dates(line)
        if _PHASE.match(line) and len(days) >= 2:
            name = _name(line, _PHASE) or f"Phase {len(phases) + 1}"
            if all(p.name.lower() != name.lower() for p in phases) and days[1] >= days[0]:
                phases.append(OfferPhase(name=name, start_date=days[0], end_date=days[1]))
        elif _MILESTONE.match(line) and days:
            title = _name(line, _MILESTONE)
            if not title:
                continue
            deliverable = _DELIVERABLE.search(line)
            milestones.append(
                OfferMilestone(
                    title=title,
                    due_date=days[0],
                    deliverable=deliverable.group(2).strip()[:2000] if deliverable else None,
                )
            )
    if not phases and not milestones:
        return None
    phases = phases[:MAX_PHASES]
    milestones = milestones[:MAX_MILESTONES]
    for m in milestones:  # the phase whose dates contain the milestone
        for p in phases:
            if p.start_date <= m.due_date <= p.end_date:
                m.phase = p.name
                break
    return OfferForm(client=client or "-", phases=phases, milestones=milestones)
