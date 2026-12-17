"""The one Borek PDF template (CR 4 and 5): every generated report (Project Health and the Task,
Milestone, Change request and Project status reports) is drawn with it, so they look alike.

Borek CI: Inter only (files in app/assets/fonts, SIL Open Font License); body 11 pt with 1.5 line
spacing; labels 9 pt bold, upper case; Indigo #0D1240, Spirit #124F94, Slate #5C6178, Mist #F3F4F8,
Hairline #E2E4EC; square corners, no shadows, no gradients; tables with a 2 px Indigo rule under
the header and 1 px Hairline rules between rows; a flat Indigo cover; the footer reads
"Borek Solutions Group · boreksolutions.de" and the page number (no "Confidential").

Status colours are the screen's: green #17735E, amber #B87800, red #C4161C, and the neutral grey.
"""

import re
from collections.abc import Sequence
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import MethodReturnValue

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONT_DIR = ASSETS / "fonts"
LOGO_WHITE = ASSETS / "logo" / "borek-logo-white.svg"  # on the Indigo cover
LOGO_INDIGO = ASSETS / "logo" / "borek-logo-indigo.svg"  # for light pages
LOGO_WIDTH = 56.0  # mm on the cover; the logo is 248 x 58 units
FAMILY = "Inter"

INDIGO = (13, 18, 64)
SPIRIT = (18, 79, 148)
SLATE = (92, 97, 120)
MIST = (243, 244, 248)
HAIRLINE = (226, 228, 236)
WHITE = (255, 255, 255)
GREEN = (23, 115, 94)
AMBER = (184, 120, 0)
RED = (196, 22, 28)

STATUS_COLOURS = {"green": GREEN, "amber": AMBER, "red": RED, "neutral": SLATE}

PX = 25.4 / 96  # one CSS pixel in millimetres
BODY_PT = 11.0
LABEL_PT = 9.0
TABLE_PT = 9.0
LEADING = 1.5
PT = 25.4 / 72
BODY_LINE = BODY_PT * LEADING * PT  # 5.8 mm
LABEL_LINE = LABEL_PT * LEADING * PT
TABLE_LINE = TABLE_PT * LEADING * PT
MARGIN = 20.0
FOOTER_TEXT = "Borek Solutions Group · boreksolutions.de"
NOTHING = "Nothing to report"

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean(text: object) -> str:
    """Printable text: no control characters, white space squeezed (cells are one block)."""
    return _CONTROL.sub("", str(text if text is not None else ""))


def cut(text: str, limit: int = 160) -> str:
    text = " ".join(clean(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


class BorekPdf(FPDF):
    """A4 portrait. `cover()` first, then sections; the footer starts on the page after it."""

    def __init__(self) -> None:
        super().__init__(orientation="portrait", unit="mm", format="A4")
        self.add_font(FAMILY, "", str(FONT_DIR / "Inter-Regular.ttf"))
        self.add_font(FAMILY, "B", str(FONT_DIR / "Inter-Bold.ttf"))
        self.set_margins(MARGIN, MARGIN, MARGIN)
        self.set_auto_page_break(auto=False)
        self.alias_nb_pages()
        self._has_cover = False
        self.set_font(FAMILY, size=BODY_PT)

    @property
    def width(self) -> float:
        return float(self.w - self.l_margin - self.r_margin)

    @property
    def bottom(self) -> float:
        """The lowest y content may reach (the footer sits below)."""
        return float(self.h - 22)

    def footer(self) -> None:
        if self._has_cover and self.page_no() == 1:
            return
        self.set_y(-14)
        self.set_font(FAMILY, size=8)
        self.set_text_color(*SLATE)
        self.set_draw_color(*HAIRLINE)
        self.set_line_width(PX)
        self.line(self.l_margin, self.get_y() - 1.5, self.w - self.r_margin, self.get_y() - 1.5)
        self.cell(self.width - 30, 5, FOOTER_TEXT)
        self.cell(30, 5, f"{self.page_no()} / {{nb}}", align="R")

    # --- cover ----------------------------------------------------------------------------

    def cover(
        self,
        *,
        kicker: str,
        title: str,
        project: str,
        details: Sequence[tuple[str, str]],
    ) -> None:
        """A flat Indigo page: the official white Borek logo, the report type, the title, the
        project and the dates. Nothing else (the footer is left off this page)."""
        self._has_cover = True
        self.add_page()
        self.set_fill_color(*INDIGO)
        self.rect(0, 0, self.w, self.h, style="F")
        x = MARGIN
        self.image(str(LOGO_WHITE), x=x, y=22, w=LOGO_WIDTH)
        self.set_text_color(*WHITE)
        self.set_xy(x, 96)
        self.set_font(FAMILY, "B", LABEL_PT)
        self.set_text_color(*WHITE)
        self.cell(self.width, LABEL_LINE, clean(kicker).upper(), new_x="LMARGIN", new_y="NEXT")
        self.ln(3)
        self.set_font(FAMILY, "B", 30)
        self.multi_cell(self.width, 13, clean(title), new_x="LMARGIN", new_y="NEXT")
        self.ln(3)
        self.set_font(FAMILY, size=14)
        self.multi_cell(self.width, 8, clean(project), new_x="LMARGIN", new_y="NEXT")
        self.set_xy(x, self.h - 70)
        for label, value in details:
            self.set_font(FAMILY, "B", LABEL_PT)
            self.cell(46, BODY_LINE, clean(label).upper())
            self.set_font(FAMILY, size=BODY_PT)
            self.cell(self.width - 46, BODY_LINE, cut(value, 90), new_x="LMARGIN", new_y="NEXT")
        self.add_page()
        self.set_text_color(*INDIGO)

    # --- text -----------------------------------------------------------------------------

    def lines(
        self, text: str, width: float, size: float = BODY_PT, bold: bool = False
    ) -> list[str]:
        self.set_font(FAMILY, "B" if bold else "", size)
        out: list[str] = self.multi_cell(
            width,
            size * LEADING * PT,
            clean(text),
            dry_run=True,
            output=MethodReturnValue.LINES,
        )
        return out or [""]

    def ensure(self, height: float) -> None:
        """Start a new page when `height` does not fit below the cursor."""
        if self.get_y() + height > self.bottom:
            self.add_page()

    def label(self, text: str, colour: tuple[int, int, int] = SLATE) -> None:
        self.set_font(FAMILY, "B", LABEL_PT)
        self.set_text_color(*colour)
        self.cell(self.width, LABEL_LINE, clean(text).upper(), new_x="LMARGIN", new_y="NEXT")

    def heading(self, text: str, status: tuple[str, str] | None = None) -> None:
        """A section heading: the label, an Indigo rule, and optionally a status word in the
        screen's colour on the right: `(colour name, word)`."""
        self.ensure(30)
        self.ln(4)
        self.set_font(FAMILY, "B", 13)
        self.set_text_color(*INDIGO)
        self.cell(self.width - 40, 8, clean(text), new_x="RIGHT")
        if status:
            self.set_font(FAMILY, "B", LABEL_PT)
            self.set_text_color(*STATUS_COLOURS.get(status[0], SLATE))
            self.cell(40, 8, clean(status[1]).upper(), align="R")
        self.ln(8)
        self.set_draw_color(*INDIGO)
        self.set_line_width(2 * PX)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(3)
        self.set_text_color(*INDIGO)

    def paragraph(self, text: str) -> None:
        self.set_font(FAMILY, size=BODY_PT)
        self.set_text_color(*INDIGO)
        for line in self.lines(text, self.width):
            self.ensure(BODY_LINE)
            self.cell(self.width, BODY_LINE, line, new_x="LMARGIN", new_y="NEXT")

    def muted(self, text: str) -> None:
        self.set_font(FAMILY, size=BODY_PT)
        self.set_text_color(*SLATE)
        self.ensure(BODY_LINE)
        self.cell(self.width, BODY_LINE, clean(text), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(*INDIGO)

    # --- blocks ---------------------------------------------------------------------------

    def facts(
        self,
        rows: Sequence[tuple[str, str]],
        colours: dict[str, str] | None = None,
        label_w: float = 52.0,
    ) -> None:
        """Label / value rows with a hairline between them. A row never splits across pages.
        `colours` maps a label to a status colour name for its value."""
        if not rows:
            self.muted(NOTHING)
            return
        value_w = self.width - label_w
        for label, value in rows:
            lines = self.lines(cut(value, 400) or "-", value_w)
            height = max(len(lines), 1) * BODY_LINE + 2
            self.ensure(height)
            top = self.get_y()
            self.set_xy(self.l_margin, top + 1)
            self.set_font(FAMILY, "B", LABEL_PT)
            self.set_text_color(*SLATE)
            self.cell(label_w, BODY_LINE, clean(label).upper())
            colour = STATUS_COLOURS.get((colours or {}).get(label, ""), INDIGO)
            bold = label in (colours or {})
            self.set_font(FAMILY, "B" if bold else "", BODY_PT)
            self.set_text_color(*colour)
            for line in lines:
                self.set_x(self.l_margin + label_w)
                self.cell(value_w, BODY_LINE, line, new_x="LMARGIN", new_y="NEXT")
            self.set_text_color(*INDIGO)
            self.set_draw_color(*HAIRLINE)
            self.set_line_width(PX)
            self.line(self.l_margin, top + height, self.w - self.r_margin, top + height)
            self.set_y(top + height)

    def facts_height(self, rows: Sequence[tuple[str, str]], label_w: float = 52.0) -> float:
        """The height `facts` will take (a row per fact, wrapped as drawn)."""
        value_w = self.width - label_w
        self.set_font(FAMILY, size=BODY_PT)
        return sum(
            max(len(self.lines(cut(v, 400) or "-", value_w)), 1) * BODY_LINE + 2 for _, v in rows
        )

    def table_height(self, columns: Sequence[str], rows: Sequence[Sequence[str]]) -> float:
        """The height `table` will take with its default widths: header and every row."""
        first = 0.34 if len(columns) > 3 else 0.5
        rest = (1 - first) / max(len(columns) - 1, 1)
        share = [first] + [rest] * (len(columns) - 1) if len(columns) > 1 else [1.0]
        widths = [self.width * s for s in share]
        total = TABLE_LINE * 2 + 12
        for row in rows:
            cells = [
                self.lines(cut(v, 300), w - 2, TABLE_PT) for v, w in zip(row, widths, strict=True)
            ]
            total += max(len(c) for c in cells) * TABLE_LINE + 2
        return total

    def kpis(self, items: Sequence[tuple[str, str]]) -> None:
        """Figures in a row of Mist tiles (value 20 pt bold, label 9 pt)."""
        if not items:
            return
        tile = self.width / len(items)
        self.ensure(26)
        top = self.get_y()
        for i, (label, value) in enumerate(items):
            x = self.l_margin + i * tile
            self.set_fill_color(*MIST)
            self.rect(x, top, tile - 2, 22, style="F")
            self.set_xy(x + 4, top + 3)
            self.set_font(FAMILY, "B", 20)
            self.set_text_color(*INDIGO)
            self.cell(tile - 8, 9, cut(value, 14))
            self.set_xy(x + 4, top + 13)
            self.set_font(FAMILY, "B", 8)
            self.set_text_color(*SLATE)
            self.cell(tile - 8, 5, cut(label, 28).upper())
        self.set_xy(self.l_margin, top + 26)
        self.set_text_color(*INDIGO)

    def bars(self, items: Sequence[tuple[str, int]]) -> None:
        """A horizontal bar per label (Spirit, flat) with the count at the right."""
        top = max((n for _, n in items), default=0)
        room = self.width - 90
        for label, count in items:
            self.ensure(BODY_LINE)
            y = self.get_y()
            self.set_font(FAMILY, size=10)
            self.set_text_color(*INDIGO)
            self.cell(60, BODY_LINE, cut(label, 28))
            length = room * count / top if top else 0
            if length:
                self.set_fill_color(*SPIRIT)
                self.rect(self.l_margin + 60, y + 1.6, length, BODY_LINE - 3.2, style="F")
            self.set_x(self.l_margin + self.width - 30)
            self.cell(30, BODY_LINE, str(count), align="R", new_x="LMARGIN", new_y="NEXT")

    def table(
        self,
        columns: Sequence[str],
        rows: Sequence[Sequence[str]],
        widths: Sequence[float] | None = None,
        note: str | None = None,
    ) -> None:
        """Header in Slate bold capitals over a 2 px Indigo rule; rows split by 1 px Hairline
        rules; cells wrap; a row never splits across pages and the header repeats."""
        if not rows:
            self.muted(NOTHING)
            return
        if widths is None:
            first = 0.34 if len(columns) > 3 else 0.5
            rest = (1 - first) / max(len(columns) - 1, 1)
            share = [first] + [rest] * (len(columns) - 1) if len(columns) > 1 else [1.0]
            widths = [self.width * s for s in share]

        def header() -> None:
            self.ensure(TABLE_LINE * 2 + 12)
            self.set_font(FAMILY, "B", 8)
            self.set_text_color(*SLATE)
            for column, w in zip(columns, widths, strict=True):
                self.cell(w, TABLE_LINE + 1, cut(column, 40).upper())
            self.ln(TABLE_LINE + 1)
            self.set_draw_color(*INDIGO)
            self.set_line_width(2 * PX)
            self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
            self.ln(0.8)

        header()
        for row in rows:
            cells = [
                self.lines(cut(v, 300), w - 2, TABLE_PT) for v, w in zip(row, widths, strict=True)
            ]
            height = max(len(c) for c in cells) * TABLE_LINE + 2
            if self.get_y() + height > self.bottom:
                self.add_page()
                header()
            top = self.get_y()
            x = self.l_margin
            self.set_text_color(*INDIGO)
            for lines, w in zip(cells, widths, strict=True):
                self.set_font(FAMILY, size=TABLE_PT)
                for n, line in enumerate(lines):
                    self.set_xy(x, top + 1 + n * TABLE_LINE)
                    self.cell(w - 2, TABLE_LINE, line)
                x += w
            self.set_draw_color(*HAIRLINE)
            self.set_line_width(PX)
            self.line(self.l_margin, top + height, self.w - self.r_margin, top + height)
            self.set_xy(self.l_margin, top + height)
        if note:
            self.ln(1)
            self.set_font(FAMILY, size=9)
            self.set_text_color(*SLATE)
            self.ensure(TABLE_LINE)
            self.cell(self.width, TABLE_LINE, clean(note), new_x="LMARGIN", new_y="NEXT")
            self.set_text_color(*INDIGO)
