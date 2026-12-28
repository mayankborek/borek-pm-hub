"""Portfolio overview as a PDF (BE-08): the Project Health page on paper, A4 landscape.

Content agreed with Mayank 09.12 (vault "BE-08 PDF Content Proposal" + BE-06 updates): no money,
roadmap as a table, open attention items only, change requests included, empty sections say
"Nothing to show", figures are today's (no `as_of`), health verdict + reasons per project, worst
first. Every section is built from the same project list as `GET /portfolio-health`, so the PDF
never shows a project the reader could not open on the page.
"""

from datetime import UTC, date, datetime
from typing import Any

from fpdf import FPDF
from fpdf.enums import MethodReturnValue
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.attention.models import AttentionItem, AttentionState
from app.change_requests import service as change_requests
from app.change_requests.models import OPEN_STATUSES
from app.common.enums import ProjectType
from app.portfolio_health import overview
from app.portfolio_health.schemas import (
    BlockedTasksOut,
    HealthReason,
    HealthReasonCode,
    PortfolioHealthOut,
    ProjectHealthRow,
)
from app.tasks.pdf_export import DATE, ENCODING, printable
from app.users.models import User

INDIGO = (13, 18, 64)
GREY = (92, 97, 120)
LINE = (226, 228, 236)
SHADE = (243, 244, 248)
LEVEL_COLOURS = {
    "needs_intervention": (196, 43, 28),
    "needs_attention": (184, 120, 0),
    "on_track": (16, 124, 65),
}
LEVEL_LABELS = {
    "needs_intervention": "Needs intervention",
    "needs_attention": "Needs attention",
    "on_track": "On track",
}
# More rows than this in one table: the first ones and "Showing x of y".
MAX_ROWS = 300
NOTHING = "Nothing to show."
LINE_HEIGHT = 4.2
MAX_LINES = 4


def _label(value: str | None) -> str:
    return "" if value is None else value.replace("_", " ").capitalize()


def _day(value: date | datetime | None) -> str:
    return "" if value is None else value.strftime(DATE)


def _plural(count: str, word: str) -> str:
    return word if count == "1" else f"{word}s"


def reason_text(reason: HealthReason) -> str:
    """One short phrase per reason, as the page shows it."""
    detail = reason.detail or ""
    texts = {
        HealthReasonCode.RAG_RED: "Report red",
        HealthReasonCode.CLIENT_AT_RISK: "Client at risk",
        HealthReasonCode.BLOCKER: "Blocker",
        HealthReasonCode.MILESTONE_LATE: f"Late milestone {detail}".strip(),
        HealthReasonCode.BEHIND_PLAN: f"{detail} pts behind plan",
        HealthReasonCode.RAG_AMBER: "Report amber",
        HealthReasonCode.BLOCKER_TO_DISCUSS: "Blocker to discuss",
        HealthReasonCode.NO_DEVELOPER: "No developer",
        HealthReasonCode.TASKS_PAST_DUE: f"{detail} {_plural(detail, 'task')} past due",
        HealthReasonCode.ATTENTION_ITEMS_OPEN: (
            f"{detail} open {_plural(detail, 'attention item')}"
        ),
        HealthReasonCode.CLIENT_STATUS_STALE: "Client status out of date",
        HealthReasonCode.BLOCKER_STATUS_STALE: "Team status out of date",
    }
    return texts[reason.code]


def _progress(row: ProjectHealthRow) -> str:
    actual = "-" if row.progress is None else f"{row.progress}%"
    planned = "-" if row.planned_progress is None else f"{row.planned_progress}%"
    return f"{actual} / {planned}"


def _stamp(at: datetime | None, by: Any) -> str:
    if at is None:
        return "Never"
    return f"{_day(at)} {by.name}" if by else _day(at)


class _Pdf(FPDF):
    footer_text = ""

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", size=7)
        self.set_text_color(*GREY)
        width = self.w - self.l_margin - self.r_margin
        self.cell(width / 2, 5, printable(self.footer_text))
        self.cell(width / 2, 5, f"{self.page_no()} / {{nb}}", align="R")


class _Writer:
    def __init__(self, footer: str, title: str) -> None:
        self.pdf = _Pdf(orientation="landscape", unit="mm", format="A4")
        # printable() keeps text in windows-1252; the core fonts must use the same encoding.
        self.pdf.core_fonts_encoding = ENCODING
        self.pdf.footer_text = footer
        self.pdf.set_title(printable(title))
        self.pdf.set_auto_page_break(auto=True, margin=16)
        self.pdf.add_page()
        self.width = self.pdf.w - self.pdf.l_margin - self.pdf.r_margin
        self.section = 0

    def heading(self, text: str, note: str | None = None) -> None:
        pdf = self.pdf
        self.section += 1
        if pdf.get_y() > pdf.h - 45:  # keep a heading with its first rows
            pdf.add_page()
        pdf.ln(3)
        pdf.set_font("Helvetica", style="B", size=11)
        pdf.set_text_color(*INDIGO)
        pdf.cell(
            self.width, 7, printable(f"{self.section:02d}  {text}"), new_x="LMARGIN", new_y="NEXT"
        )
        if note:
            self.muted(note)

    def muted(self, text: str) -> None:
        self.pdf.set_font("Helvetica", size=8)
        self.pdf.set_text_color(*GREY)
        self.pdf.cell(self.width, 5, printable(text), new_x="LMARGIN", new_y="NEXT")
        self.pdf.set_text_color(*INDIGO)

    def tiles(self, tiles: list[tuple[str, str]]) -> None:
        pdf = self.pdf
        tile = self.width / len(tiles)
        pdf.set_draw_color(*LINE)
        y = pdf.get_y() + 1
        for i, (value, label) in enumerate(tiles):
            x = pdf.l_margin + i * tile
            pdf.rect(x + 1, y, tile - 2, 17)
            pdf.set_xy(x + 3, y + 2)
            pdf.set_font("Helvetica", style="B", size=14)
            pdf.set_text_color(*INDIGO)
            pdf.cell(tile - 6, 7, printable(value))
            pdf.set_xy(x + 3, y + 10)
            pdf.set_font("Helvetica", size=7)
            pdf.set_text_color(*GREY)
            pdf.cell(tile - 6, 5, printable(label))
        pdf.set_text_color(*INDIGO)
        pdf.set_xy(pdf.l_margin, y + 20)

    def table(
        self,
        columns: list[tuple[str, float]],
        rows: list[list[str]],
        *,
        total: int | None = None,
        colours: list[tuple[int, int, int] | None] | None = None,
        colour_column: int | None = None,
    ) -> None:
        """`columns`: (title, share of the width). Long cell text is cut with "..."."""
        pdf = self.pdf
        if not rows:
            self.muted(NOTHING)
            return
        widths = [self.width * share for _, share in columns]

        def header() -> None:
            pdf.set_font("Helvetica", style="B", size=7.5)
            pdf.set_fill_color(*SHADE)
            pdf.set_text_color(*INDIGO)
            for (title, _), w in zip(columns, widths, strict=True):
                pdf.cell(w, 6, printable(title), fill=True)
            pdf.ln()
            pdf.set_font("Helvetica", size=7.5)

        header()
        for index, row in enumerate(rows):
            # Long texts (reasons, notes, items) wrap, up to MAX_LINES lines per cell.
            cells = [
                self._lines(printable(value), w - 2) for value, w in zip(row, widths, strict=True)
            ]
            height = LINE_HEIGHT * max(len(lines) for lines in cells) + 1
            if pdf.get_y() + height > pdf.h - 18:
                pdf.add_page()
                header()
            top, x = pdf.get_y(), pdf.l_margin
            for column, (lines, w) in enumerate(zip(cells, widths, strict=True)):
                colour = colours[index] if colours and column == colour_column else None
                pdf.set_text_color(*(colour or INDIGO))
                pdf.set_xy(x, top + 0.5)
                pdf.multi_cell(w, LINE_HEIGHT, "\n".join(lines))
                x += w
            pdf.set_draw_color(*LINE)
            pdf.line(pdf.l_margin, top + height, pdf.l_margin + self.width, top + height)
            pdf.set_xy(pdf.l_margin, top + height)
        pdf.set_text_color(*INDIGO)
        if total is not None and total > len(rows):
            self.muted(f"Showing {len(rows)} of {total} rows.")

    def _lines(self, text: str, width: float) -> list[str]:
        if not text:
            return [""]
        lines: list[str] = self.pdf.multi_cell(
            width, LINE_HEIGHT, text, dry_run=True, output=MethodReturnValue.LINES
        )
        # fpdf returns the lines already in its own form (windows-1252 bytes read as latin-1):
        # turn them back into text, or rendering them encodes twice and fails on “ ” – …
        lines = [line.encode("latin-1").decode(ENCODING) for line in lines]
        if len(lines) > MAX_LINES:
            lines = lines[:MAX_LINES]
            lines[-1] = lines[-1][: max(0, len(lines[-1]) - 3)] + "..."
        return lines

    def output(self) -> bytes:
        return bytes(self.pdf.output())


def build_overview_pdf(
    *,
    health: PortfolioHealthOut,
    blocked: BlockedTasksOut,
    attention: list[tuple[str, AttentionItem]],
    requests: list[dict[str, str]],
    requests_total: int,
    waiting: int,
    tab: str,
    prepared_for: str,
    generated_at: datetime,
) -> bytes:
    rows = health.projects
    summary = health.summary
    doc = _Writer(
        footer=f"Borek Flow · Portfolio overview · {tab}    {generated_at:{DATE} %H:%M} UTC",
        title=f"Portfolio overview - {tab}",
    )
    pdf, width = doc.pdf, doc.width

    # 01 header
    pdf.set_font("Helvetica", style="B", size=9)
    pdf.set_text_color(18, 79, 148)
    pdf.cell(width, 5, printable(f"PROJECT HEALTH / {tab.upper()}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*INDIGO)
    pdf.set_font("Helvetica", style="B", size=20)
    pdf.cell(width, 10, "Portfolio overview", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_fill_color(*SHADE)
    details = (
        ("REPORTING DATE", _day(health.today)),
        ("PROJECTS", str(summary.projects)),
        ("PREPARED FOR", prepared_for),
        ("GENERATED", f"{generated_at:{DATE} %H:%M} UTC"),
    )
    quarter = width / len(details)
    pdf.set_font("Helvetica", style="B", size=7)
    pdf.set_text_color(*GREY)
    for label, _ in details:
        pdf.cell(quarter, 5, label, fill=True)
    pdf.ln()
    pdf.set_font("Helvetica", size=9)
    pdf.set_text_color(*INDIGO)
    for _, value in details:
        pdf.cell(quarter, 6, printable(value), fill=True)
    pdf.ln(8)

    # 02 summary
    doc.heading(
        "Summary",
        f"{summary.tasks.open} open tasks, {summary.tasks.on_hold} on hold, "
        f"{summary.tasks.past_due} past due. Figures as of today.",
    )
    by = summary.by_health
    doc.tiles(
        [
            (str(by.get("needs_intervention", 0)), "Need intervention"),
            (str(by.get("needs_attention", 0)), "Need attention"),
            (str(by.get("on_track", 0)), "On track"),
            (str(summary.client_at_risk), "Client at risk"),
            (str(summary.blockers), "Blockers"),
            (str(summary.no_developer), "No developer"),
            (str(summary.stale_boards), "Status out of date"),
            (str(summary.late_milestones), "Late milestones"),
        ]
    )

    # 03 projects and health
    doc.heading("Projects and health", "Worst first. Progress: actual / planned.")
    doc.table(
        [
            ("Health", 0.10),
            ("Code", 0.05),
            ("Project", 0.14),
            ("Client", 0.10),
            ("Lead PM", 0.10),
            ("Status", 0.07),
            ("Report", 0.05),
            ("Progress", 0.07),
            ("Why", 0.32),
        ],
        [
            [
                LEVEL_LABELS[r.health.level.value],
                r.code,
                r.name,
                r.client_organisation.name if r.client_organisation else "Internal",
                ", ".join(p.name for p in r.leads) or "-",
                _label(r.status),
                _label(r.rag) or "-",
                _progress(r),
                "; ".join(reason_text(x) for x in r.health.reasons) or "-",
            ]
            for r in rows
        ],
        colours=[LEVEL_COLOURS[r.health.level.value] for r in rows],
        colour_column=0,
    )

    # 04 roadmap
    doc.heading("Roadmap")

    def phase(r: ProjectHealthRow) -> str:
        p = r.current_phase
        if p is None:
            return "-"
        return f"{p.name} ({'-' if p.progress is None else f'{p.progress}%'})"

    def next_milestone(r: ProjectHealthRow) -> str:
        m = r.next_milestone
        if m is None:
            return "-"
        return f"{m.code} {m.name}, {_day(m.due_date)} ({_label(m.state.value)})"

    doc.table(
        [
            ("Code", 0.06),
            ("Project", 0.16),
            ("Timeline", 0.15),
            ("Current phase", 0.20),
            ("Next milestone", 0.31),
            ("Late milestones", 0.12),
        ],
        [
            [
                r.code,
                r.name,
                (
                    f"{_day(r.timeline_start)} - {_day(r.timeline_end)}"
                    if r.timeline_start and r.timeline_end
                    else "No dates yet"
                ),
                phase(r),
                next_milestone(r),
                str(r.late_milestones),
            ]
            for r in rows
        ],
    )

    # 05 client management
    doc.heading("Client management")
    doc.table(
        [
            ("Code", 0.06),
            ("Project", 0.16),
            ("Client status", 0.10),
            ("Reason", 0.44),
            ("Updated", 0.18),
            ("Out of date", 0.06),
        ],
        [
            [
                r.code,
                r.name,
                _label(r.client.status.value),
                r.client.reason or "",
                _stamp(r.client.updated_at, r.client.updated_by),
                "Yes" if r.client.stale else "",
            ]
            for r in rows
        ],
    )

    # 06 team management
    doc.heading("Team management")
    doc.table(
        [
            ("Code", 0.06),
            ("Project", 0.13),
            ("Team", 0.27),
            ("Blocker", 0.08),
            ("Note", 0.28),
            ("Updated", 0.12),
            ("Out of date", 0.06),
        ],
        [
            [
                r.code,
                r.name,
                (
                    ", ".join(f"{m.name} ({_label(m.project_role.value)})" for m in r.team.members)
                    + (" - No developer" if r.team.no_developer else "")
                ).strip(" -")
                or "No members",
                _label(r.team.blocker_status.value),
                r.team.blocker_note or "",
                _stamp(r.team.updated_at, r.team.updated_by),
                "Yes" if r.team.stale else "",
            ]
            for r in rows
        ],
    )

    # 07 on-hold tasks
    doc.heading("On-hold tasks", "Longest blocked first.")
    doc.table(
        [
            ("Key", 0.07),
            ("Title", 0.24),
            ("Project", 0.07),
            ("Category", 0.12),
            ("Reason", 0.28),
            ("Blocked since", 0.09),
            ("Assignee", 0.13),
        ],
        [
            [
                t.key,
                t.title,
                t.project.code,
                _label(t.blocked_category or "other"),
                t.blocked_reason or "",
                _day(t.blocked_at),
                t.assignee.name if t.assignee else "",
            ]
            for t in blocked.items
        ],
        total=blocked.total,
    )

    # 08 needs management attention
    doc.heading("Needs management attention", "Open and communicated items.")
    doc.table(
        [("Project", 0.08), ("Item", 0.62), ("Type", 0.11), ("State", 0.10), ("Raised", 0.09)],
        [
            [code, item.text, _label(item.item_type), _label(item.state), _day(item.created_at)]
            for code, item in attention
        ],
    )

    # 09 change requests
    doc.heading("Change requests", f"{waiting} waiting for a decision. Newest first.")
    doc.table(
        [
            ("Code", 0.07),
            ("Project", 0.07),
            ("Title", 0.42),
            ("Size", 0.08),
            ("Status", 0.10),
            ("Delivery", 0.10),
            ("Raised", 0.16),
        ],
        [
            [
                r["code"],
                r["project"],
                r["title"],
                r["size"],
                r["status"],
                r["delivery"],
                r["raised"],
            ]
            for r in requests
        ],
        total=requests_total,
    )
    return doc.output()


async def overview_pdf(
    session: AsyncSession, user: User, *, project_type: ProjectType | None
) -> bytes:
    """Gather every section for the user's overview projects and render the PDF."""
    health = await overview.portfolio_health(session, user, project_type=project_type)
    ids = {r.project_id for r in health.projects}
    codes = {r.project_id: r.code for r in health.projects}
    blocked = await overview.blocked_tasks(
        session,
        user,
        project_type=project_type,
        project_id=None,
        category=None,
        page=1,
        page_size=MAX_ROWS,
    )
    attention: list[tuple[str, AttentionItem]] = []
    if ids:
        items = await session.scalars(
            select(AttentionItem)
            .where(
                AttentionItem.project_id.in_(ids),
                AttentionItem.archived_at.is_(None),
                AttentionItem.state.in_(
                    (AttentionState.OPEN.value, AttentionState.COMMUNICATED.value)
                ),
            )
            .order_by(AttentionItem.created_at)
        )
        attention = sorted(
            ((codes[i.project_id], i) for i in items), key=lambda pair: pair[0]
        )  # stable: oldest first within a project
    found, _ = await change_requests.list_all(
        session, user, status=None, size=None, project_id=None, q=None
    )
    found = [(r, p) for r, p in found if p.id in ids]
    outs = await change_requests.requests_out(session, [r for r, _ in found[:MAX_ROWS]])
    requests = [
        {
            "code": out.code,
            "project": project.code,
            "title": out.title,
            "size": _label(out.size) if out.size else "",
            "status": _label(out.status),
            "delivery": _label(out.delivery) if out.delivery else "",
            "raised": _day(out.created_at),
        }
        for out, (_, project) in zip(outs, found, strict=False)
    ]
    waiting = sum(1 for r, _ in found if r.status in OPEN_STATUSES)
    tab = {
        None: "All projects",
        ProjectType.INTERNAL: "Internal",
        ProjectType.EXTERNAL: "External",
    }[project_type]
    return build_overview_pdf(
        health=health,
        blocked=blocked,
        attention=attention,
        requests=requests,
        requests_total=len(found),
        waiting=waiting,
        tab=tab,
        prepared_for=f"{user.name} ({_label(user.global_role)})",
        generated_at=datetime.now(UTC),
    )
