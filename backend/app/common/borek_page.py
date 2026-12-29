"""The Borek report (A4, Borek CI "White Paper Master 2.1"): cover, contents, one content page per
chapter and a closing page. One layout for the preview in the app and for the PDF.

`layout()` places every line of a `BorekDocument` on A4 pages in CSS pixels (794 x 1123), with the
sizes and distances of the master. The PDF (`build_pdf`) and the app (which draws the same numbers
as SVG) only paint what it returns, so the two can not differ: same line breaks, same page breaks,
same positions.

Inter only, square corners, no shadows, no icons. A chapter that does not fit goes on on the next
page; one marked `one_page` shortens its longest table instead and says how many rows are left out.
"""

from collections.abc import Callable, Iterator
from functools import lru_cache
from typing import Literal

from fontTools.ttLib import TTFont  # type: ignore[import-untyped]
from fpdf import FPDF
from pydantic import BaseModel, Field

from app.common.borek_pdf import ASSETS, FONT_DIR, clean

PAGE_WIDTH, PAGE_HEIGHT = 794, 1123
MARGIN = 64.0
WIDTH = PAGE_WIDTH - 2 * MARGIN
RIGHT = PAGE_WIDTH - MARGIN
BOTTOM = PAGE_HEIGHT - 72.0  # content ends above the footer
FOOTER_TEXT = "Borek Solutions Group · boreksolutions.de"
COMPANY = "Borek Solutions Group"
ADDRESS = "Altewiekring 20 A · 38102 Braunschweig"
PHONE = "+49 531 28354 162"
WEBSITE = "boreksolutions.de"

INDIGO, SPIRIT, SLATE, GREY = "#0D1240", "#124F94", "#5C6178", "#8A90A5"
MUTED, FOG, WHITE = "#9AA0B3", "#C9CEE0", "#FFFFFF"
MIST, HAIRLINE, RULE = "#F3F4F8", "#E2E4EC", "#D5DDE9"

LIGHT, REGULAR, MEDIUM, SEMIBOLD, BOLD = 300, 400, 500, 600, 700
FONT_FILES = {
    LIGHT: "Inter-Light.ttf",
    REGULAR: "Inter-Regular.ttf",
    MEDIUM: "Inter-Medium.ttf",
    SEMIBOLD: "Inter-SemiBold.ttf",
    BOLD: "Inter-Bold.ttf",
}

# The images of the master. The cover photo is cropped to A4 and has its Indigo layer (62 %) in it.
IMAGES = {
    "cover": ASSETS / "report-cover.jpg",
    "logo_white": ASSETS / "logo" / "borek-wordmark-white.svg",  # 217 x 58 units
    "logo_dark": ASSETS / "logo" / "borek-wordmark-dark.svg",  # 248 x 58 units
}

LABELS = {
    "en": {
        "contents": "Contents",
        "in_short": "In short",
        "publisher": "Publisher",
        "project_client": "Project / Client",
        "contact": "Contact",
        "takeaway": "The takeaway",
        "conclusion": "Conclusion",
        "project_manager": "Project Manager",
        "since": "Family-owned since 1781",
        "claim": "Your AI department. Delivered, not built",
        "more": "+ {n} more, not shown on this page.",
    },
    "de": {
        "contents": "Inhalt",
        "in_short": "Kurz gesagt",
        "publisher": "Herausgeber",
        "project_client": "Projekt / Kunde",
        "contact": "Kontakt",
        "takeaway": "Das Wesentliche",
        "conclusion": "Fazit",
        "project_manager": "Projektmanager",
        "since": "Familienunternehmen seit 1781",
        "claim": "Ihre KI-Abteilung. Geliefert, nicht gebaut",
        "more": "+ {n} weitere, auf dieser Seite nicht gezeigt.",
    },
}


# --- what a report says ---------------------------------------------------------------------------


class DocFigure(BaseModel):
    value: str
    label: str


class DocCard(BaseModel):
    heading: str
    text: str


class DocTable(BaseModel):
    """The last column stands out in Indigo: the state, the status, the owner."""

    caption: str = ""
    text: str | None = Field(default=None, description="Under the caption; also without a table.")
    columns: list[str] = Field(default=[], description="All empty = no header row.")
    rows: list[list[str]] = []


class DocChapter(BaseModel):
    kicker: str = Field(description="Its name in the contents, one to four words.")
    title: str = Field(description="What was found, as a statement.")
    intro: str | None = None
    cards: list[DocCard] = Field(default=[], description="At most two.")
    figures: list[DocFigure] = Field(default=[], description="At most three.")
    tables: list[DocTable] = []
    takeaway: str = ""
    one_page: bool = Field(default=False, description="Its tables are shortened to fit one page.")


class DocConclusion(BaseModel):
    headline: str
    summary: str = ""
    ask: str = Field(default="", description="What is needed from whom.")
    closing_line: str = ""


class BorekDocument(BaseModel):
    language: Literal["en", "de"] = "en"
    report_type: str
    title: str
    subtitle: str
    cover_columns: list[DocCard] = Field(description="Project, Status and Team on the cover.")
    in_short: list[str]
    basis: str = Field(description="Where the figures are from, under In short.")
    project: str
    client: str
    manager: str
    chapters: list[DocChapter]
    conclusion: DocConclusion
    note: str | None = Field(default=None, description="Small print on the last content page.")
    month: str = Field(description="MM / YYYY.")


# --- where it goes --------------------------------------------------------------------------------


class PageRect(BaseModel):
    x: float
    y: float
    w: float
    h: float
    fill: str
    opacity: float = 1


class PageText(BaseModel):
    x: float
    y: float = Field(description="Baseline.")
    text: str
    size: float
    weight: int
    fill: str
    spacing: float = 0
    width: float = Field(description="How wide the text is set.")
    opacity: float = 1


class PageImage(BaseModel):
    name: Literal["cover", "logo_white", "logo_dark"]
    x: float
    y: float
    w: float
    h: float


class BorekPage(BaseModel):
    """Painted in this order: images, rects, texts. The background is white; the closing page
    starts with an Indigo rect, so its logo is an image `over` it."""

    images: list[PageImage] = []
    rects: list[PageRect] = []
    over: list[PageImage] = Field(default=[], description="Images on top of the rects.")
    texts: list[PageText] = []


# --- text measurement -----------------------------------------------------------------------------


@lru_cache(maxsize=len(FONT_FILES))
def _advances(weight: int) -> dict[int, float]:
    """Advance width per character, as a share of the font size."""
    font = TTFont(str(FONT_DIR / FONT_FILES[weight]), lazy=True)
    units = font["head"].unitsPerEm
    metrics = font["hmtx"].metrics
    return {code: metrics[glyph][0] / units for code, glyph in font.getBestCmap().items()}


def _printable(text: str) -> str:
    """Characters Inter has no glyph for (emoji, some scripts) become a square, in the preview and
    in the PDF alike; joiners and variation selectors go."""
    known = _advances(REGULAR)
    return "".join(
        c if c == "\n" or ord(c) in known else "\u25a1"
        for c in clean(text).replace("\t", " ")
        if not (0x200B <= ord(c) <= 0x200F or 0xFE00 <= ord(c) <= 0xFE0F)
    )


class Style(BaseModel, frozen=True):
    size: float
    weight: int
    fill: str
    spacing: float = 0
    line: float
    upper: bool = False
    opacity: float = 1

    def width(self, text: str) -> float:
        widths = _advances(self.weight)
        em = sum(widths.get(ord(c), 0.6) for c in text)
        return em * self.size + self.spacing * len(text)


def _pieces(word: str, style: Style, width: float) -> Iterator[str]:
    """A word that is wider than its column (a long URL) breaks between characters."""
    part = ""
    for char in word:
        if part and style.width(part + char) > width:
            yield part
            part = ""
        part += char
    if part:
        yield part


def wrap(text: str, style: Style, width: float) -> list[str]:
    text = _printable(text)
    text = text.upper() if style.upper else text
    lines: list[str] = []
    for block in text.split("\n"):
        line = ""
        for word in block.split():
            joined = f"{line} {word}" if line else word
            if style.width(joined) <= width:
                line = joined
                continue
            if line:
                lines.append(line)
            *full, line = _pieces(word, style, width)
            lines += full
        lines.append(line)
    while len(lines) > 1 and not lines[-1]:
        lines.pop()
    return lines


def balance(text: str, style: Style, width: float) -> list[str]:
    """Headings: as few lines as `wrap` needs, but of about the same length."""
    lines = wrap(text, style, width)
    if not 1 < len(lines) <= 6 or "\n" in text:
        return lines
    low, high = width / len(lines), width
    while high - low > 4:
        middle = (low + high) / 2
        tried = wrap(text, style, middle)
        if len(tried) <= len(lines) and all(style.width(t) <= middle for t in tried):
            high, lines = middle, tried
        else:
            low = middle
    return lines


SMALL_CAPS = Style(size=9.5, weight=SEMIBOLD, fill=GREY, spacing=2.4, line=11.5, upper=True)
LABEL = Style(size=9, weight=BOLD, fill=GREY, spacing=2, line=11, upper=True)
FOOTER = Style(size=8.5, weight=REGULAR, fill=MUTED, spacing=1.8, line=10.3, upper=True)
FOOTER_DARK = FOOTER.model_copy(update={"fill": WHITE, "opacity": 0.7})
NOTE = Style(size=10.5, weight=REGULAR, fill=SLATE, line=16.3)
# cover
SINCE = Style(size=9, weight=SEMIBOLD, fill=FOG, spacing=2.2, line=11, upper=True)
COVER_KICKER = Style(size=10, weight=BOLD, fill=WHITE, spacing=3, line=12, upper=True)
COVER_TITLE = Style(size=54, weight=LIGHT, fill=WHITE, spacing=-1.2, line=57.24)
COVER_TEXT = Style(size=14, weight=REGULAR, fill="#E4E7F3", line=21.7)
COVER_HEAD = Style(size=12, weight=SEMIBOLD, fill=WHITE, line=14.5)
COVER_CELL = Style(size=10.5, weight=REGULAR, fill="#D7DBEA", line=14.7)
# contents
CONTENTS_TITLE = Style(size=34, weight=LIGHT, fill=INDIGO, spacing=-0.8, line=37.4)
ENTRY_NUMBER = Style(size=13, weight=SEMIBOLD, fill=SPIRIT, line=16.3)
ENTRY = Style(size=13.5, weight=SEMIBOLD, fill=INDIGO, line=16.3)
ENTRY_PAGE = Style(size=12, weight=REGULAR, fill=SLATE, line=16.3)
IN_SHORT_LABEL = Style(size=9.5, weight=BOLD, fill=GREY, spacing=2, line=11.5, upper=True)
IN_SHORT = Style(size=14, weight=MEDIUM, fill=INDIGO, line=18.9)
BASIS = Style(size=11, weight=REGULAR, fill=SLATE, line=17.05)
IMPRINT = Style(size=11.5, weight=REGULAR, fill=INDIGO, line=18.4)
# content pages
TITLE = Style(size=28, weight=LIGHT, fill=INDIGO, spacing=-0.6, line=32.2)
INTRO = Style(size=12.5, weight=REGULAR, fill=SLATE, line=19.375)
CARD_TITLE = Style(size=14, weight=SEMIBOLD, fill=INDIGO, line=18.2)
CARD_TEXT = Style(size=11.5, weight=REGULAR, fill=SLATE, line=17.825)
FIGURE = Style(size=28, weight=BOLD, fill=INDIGO, spacing=-1, line=28)
FIGURE_LABEL = Style(size=10.5, weight=REGULAR, fill=SLATE, line=15.75)
CELL_HEAD = Style(size=8.5, weight=BOLD, fill=SLATE, spacing=1.6, line=10.3, upper=True)
CELL_HEAD_LAST = CELL_HEAD.model_copy(update={"fill": WHITE})
CELL_FIRST = Style(size=11.5, weight=SEMIBOLD, fill=INDIGO, line=16.1)
CELL = Style(size=11.5, weight=REGULAR, fill=SLATE, line=16.1)
CELL_LAST = Style(size=11.5, weight=SEMIBOLD, fill=WHITE, line=16.1)
TAKEAWAY_LABEL = Style(size=8.5, weight=BOLD, fill=MUTED, spacing=2, line=10.3, upper=True)
TAKEAWAY = Style(size=13, weight=MEDIUM, fill=INDIGO, line=17.55)
# closing page
CLOSING_KICKER = COVER_KICKER.model_copy(update={"fill": FOG})
CLOSING_TITLE = Style(size=44, weight=LIGHT, fill=WHITE, spacing=-1.2, line=47.52)
CLOSING_TEXT = Style(size=12.5, weight=REGULAR, fill="#E4E7F3", line=20)
CLOSING_ASK = CLOSING_TEXT.model_copy(update={"fill": FOG})
CLOSING_LINE = Style(size=26, weight=LIGHT, fill=WHITE, spacing=-0.6, line=29.9)
CARD_NAME = Style(size=13, weight=BOLD, fill=WHITE, line=15.7)
CARD_ROLE = Style(size=10.5, weight=SEMIBOLD, fill="#B3B3B3", line=12.7)
CARD_LINE = Style(size=10.5, weight=REGULAR, fill="#DEDEDE", line=16.8)

LOGO_WHITE = PageImage(name="logo_white", x=MARGIN, y=56, w=150, h=40.1)
LOGO_DARK = PageImage(name="logo_dark", x=RIGHT - 120, y=44, w=120, h=28.06)
TITLE_WIDTH, INTRO_WIDTH = 520.0, 560.0
CELL_GAP, LAST_PAD = 14.0, 10.0
MAX_CARDS, MAX_FIGURES = 2, 3


def _smaller(style: Style, size: float) -> Style:
    return style.model_copy(update={"size": size, "line": style.line * size / style.size})


def _column_widths(columns: list[str], rows: list[list[str]]) -> list[float]:
    """By content: every column gets its longest word, then room in proportion to its text."""
    least: list[float] = []
    wanted: list[float] = []
    for i, column in enumerate(columns):
        last = 0 < i == len(columns) - 1
        style = CELL_LAST if last else CELL if i else CELL_FIRST
        cells = [(_printable(column).upper(), CELL_HEAD)]
        cells += [(_printable(row[i]), style) for row in rows]
        words = max((s.width(w) for text, s in cells for w in text.split()), default=0)
        whole = max((s.width(p) for text, s in cells for p in text.split("\n")), default=0)
        if whole <= 80:  # a date or a state stays on one line
            words = whole
        gap = 2 * LAST_PAD if last else CELL_GAP
        least.append(min(words, 170) + gap)
        at_least = 136 if last and len(columns) <= 3 else min(words, 170)
        wanted.append(max(min(whole, 420), at_least) + gap)
    if sum(least) >= WIDTH:
        return [WIDTH * w / sum(least) for w in least]
    if sum(wanted) <= WIDTH:
        others = max(len(columns) - 1, 1)  # the last column stays as narrow as its text
        spare = (WIDTH - sum(wanted)) / others
        return [w + spare if i < others else w for i, w in enumerate(wanted)]
    room, extra = WIDTH - sum(least), sum(wanted) - sum(least)
    return [low + room * (high - low) / extra for low, high in zip(least, wanted, strict=True)]


class _Writer:
    """Puts parts on pages from top to bottom. `begin` draws what every page starts with."""

    def __init__(self, begin: Callable[["_Writer"], None] | None = None) -> None:
        self.pages: list[BorekPage] = []
        self.begin = begin
        self.y = self.top = 0.0
        self.new_page()

    @property
    def page(self) -> BorekPage:
        return self.pages[-1]

    def new_page(self) -> None:
        self.pages.append(BorekPage())
        self.y = 0.0
        if self.begin:
            self.begin(self)
        self.top = self.y

    def ensure(self, height: float) -> None:
        if self.y + height > BOTTOM and self.y > self.top:
            self.new_page()

    def rect(self, x: float, y: float, w: float, h: float, fill: str, opacity: float = 1) -> None:
        self.page.rects.append(
            PageRect(
                x=round(x, 2),
                y=round(y, 2),
                w=round(w, 2),
                h=round(h, 2),
                fill=fill,
                opacity=opacity,
            )
        )

    def panel(self, x: float, y: float, w: float, h: float) -> None:
        """Mist with a hairline around it."""
        self.rect(x, y, w, h, HAIRLINE)
        self.rect(x + 1, y + 1, w - 2, h - 2, MIST)

    def line(self, text: str, style: Style, x: float, top: float) -> None:
        """One line of text, set in its line height as a browser does."""
        if not text:
            return
        baseline = top + style.line / 2 + style.size * 0.364  # half of Inter's ascent - descent
        self.page.texts.append(
            PageText(
                x=round(x, 2),
                y=round(baseline, 2),
                text=text,
                size=style.size,
                weight=style.weight,
                fill=style.fill,
                spacing=style.spacing,
                width=round(style.width(text), 2),
                opacity=style.opacity,
            )
        )

    def line_right(self, text: str, style: Style, top: float) -> None:
        text = _printable(text).upper() if style.upper else _printable(text)
        self.line(text, style, RIGHT - style.width(text), top)

    def block(self, lines: list[str], style: Style, x: float, top: float) -> float:
        """Lines that stay together; the position under them."""
        for line in lines:
            self.line(line, style, x, top)
            top += style.line
        return top

    def flow(self, lines: list[str], style: Style, x: float = MARGIN) -> None:
        """Lines one under the other, onto the next page where needed."""
        for line in lines:
            self.ensure(style.line)
            self.line(line, style, x, self.y)
            self.y += style.line

    # --- parts of a content page --------------------------------------------------------------

    def cards(self, cards: list[DocCard]) -> None:
        cards = cards[:MAX_CARDS]
        if not cards:
            return
        width = (WIDTH - 16) / 2
        inner = width - 42
        texts = [
            (wrap(c.heading, CARD_TITLE, inner), wrap(c.text, CARD_TEXT, inner)) for c in cards
        ]
        height = max(
            38 + LABEL.line + 8 + len(h) * CARD_TITLE.line + 8 + len(t) * CARD_TEXT.line
            for h, t in texts
        )
        self.ensure(22 + height)
        self.y += 22
        for i, (heading, text) in enumerate(texts):
            x = MARGIN + i * (width + 16)
            self.panel(x, self.y, width, height)
            top = self.y + 19
            self.line(f"{i + 1:02}", LABEL, x + 21, top)
            top = self.block(heading, CARD_TITLE, x + 21, top + LABEL.line + 8)
            self.block(text, CARD_TEXT, x + 21, top + 8)
        self.y += height

    def figures(self, figures: list[DocFigure]) -> None:
        figures = figures[:MAX_FIGURES]
        if not figures:
            return
        width = (WIDTH - 40) / MAX_FIGURES
        labels = [wrap(f.label, FIGURE_LABEL, width) for f in figures]
        height = 13 + FIGURE.line + 6 + max(map(len, labels)) * FIGURE_LABEL.line
        self.ensure(22 + height)
        self.y += 22
        for i, (figure, label) in enumerate(zip(figures, labels, strict=True)):
            x = MARGIN + i * (width + 20)
            self.rect(x, self.y, width, 1, RULE)
            value, style = _printable(figure.value), FIGURE
            while style.width(value) > width and style.size > 9:
                style = style.model_copy(update={"size": style.size - 1, "spacing": 0})
            self.line(value, style, x, self.y + 13)
            self.block(label, FIGURE_LABEL, x, self.y + 13 + FIGURE.line + 6)
        self.y += height

    def table(self, table: DocTable, more: int, more_text: str) -> None:
        self.ensure(26 + LABEL.line + 80)
        self.y += 26
        if table.caption:
            self.flow(wrap(table.caption, LABEL, WIDTH), LABEL)
            self.y += 14
        if table.text:
            self.flow(wrap(table.text, CELL, WIDTH), CELL)
            self.y += 8 if table.rows else 0
        if table.rows:
            self._rows(table)
        if more:
            self.y += 8
            self.flow(wrap(more_text.format(n=more), NOTE, WIDTH), NOTE)

    def _rows(self, table: DocTable) -> None:
        columns, pad = table.columns, 9.0
        widths = _column_widths(columns, table.rows)
        last = len(columns) - 1 if len(columns) > 1 else -1
        gaps = [2 * LAST_PAD if i == last else CELL_GAP for i in range(len(columns))]
        lefts = [
            MARGIN + sum(widths[:i]) + (LAST_PAD if i == last else 0) for i in range(len(columns))
        ]
        filled = MARGIN + sum(widths[:last]) if last > 0 else 0.0
        heads = [
            wrap(c, CELL_HEAD, w - g) if c else []
            for c, w, g in zip(columns, widths, gaps, strict=True)
        ]
        head_lines = max(map(len, heads), default=0)
        head_height = head_lines * CELL_HEAD.line + 18 if head_lines else 1.0

        def header() -> None:
            self.rect(MARGIN, self.y + head_height - (2 if head_lines else 1), WIDTH, 2, INDIGO)
            if last > 0:
                self.rect(filled, self.y, widths[last], head_height, INDIGO)
            for i, lines in enumerate(heads):
                # Headers stand on the rule, also next to one that takes two lines.
                top = self.y + 8 + (head_lines - len(lines)) * CELL_HEAD.line
                self.block(lines, CELL_HEAD_LAST if i == last else CELL_HEAD, lefts[i], top)
            self.y += head_height

        styles = [CELL_LAST if i == last else CELL if i else CELL_FIRST for i in range(len(widths))]
        body = [
            [wrap(v, s, w - g) for v, s, w, g in zip(row, styles, widths, gaps, strict=True)]
            for row in table.rows
        ]
        first = max(len(c) for c in body[0])
        self.ensure(head_height + min(first, 6) * CELL.line + 2 * pad + 1)
        header()
        page_room = BOTTOM - self.top - head_height - 2 * pad - 1
        for cells in body:
            left = max(len(c) for c in cells)
            done = 0
            while left:
                room = int((BOTTOM - self.y - 2 * pad - 1) // CELL.line)
                if left > room and (left * CELL.line <= page_room or room < 1):
                    # A row stays whole on the next page; only one longer than a page is split.
                    self.new_page()
                    header()
                    continue
                part = min(left, room)
                height = part * CELL.line + 2 * pad + 1
                self.rect(MARGIN, self.y + height - 1, WIDTH, 1, HAIRLINE)
                if last > 0:
                    self.rect(filled, self.y, widths[last], height, INDIGO)
                    self.rect(filled, self.y + height - 1, widths[last], 1, WHITE, 0.15)
                for lines, style, x in zip(cells, styles, lefts, strict=True):
                    self.block(lines[done : done + part], style, x, self.y + pad)
                self.y += height
                done += part
                left -= part

    def takeaway(self, label: str, text: str) -> None:
        if not text:
            return
        lines = wrap(text, TAKEAWAY, WIDTH - 42)
        height = 30 + TAKEAWAY_LABEL.line + 6 + len(lines) * TAKEAWAY.line
        self.ensure(22 + height)
        self.y += 22
        self.panel(MARGIN, self.y, WIDTH, height)
        top = self.y + 15
        self.line(_printable(label).upper(), TAKEAWAY_LABEL, MARGIN + 21, top)
        self.block(lines, TAKEAWAY, MARGIN + 21, top + TAKEAWAY_LABEL.line + 6)
        self.y += height


# --- the pages of the master ----------------------------------------------------------------------


def _cover(doc: BorekDocument) -> BorekPage:
    w = _Writer()
    w.page.images = [
        PageImage(name="cover", x=0, y=0, w=PAGE_WIDTH, h=PAGE_HEIGHT),
        LOGO_WHITE,
    ]
    w.line_right(LABELS[doc.language]["since"], SINCE, 60)
    kicker = wrap(f"Borek Flow · {doc.report_type}", COVER_KICKER, WIDTH)
    subtitle = wrap(doc.subtitle, COVER_TEXT, 520)
    width = (WIDTH - 40) / 3
    columns = [
        (wrap(c.heading, COVER_HEAD, width), wrap(c.text, COVER_CELL, width))
        for c in doc.cover_columns[:3]
    ]
    column_height = max(
        (13 + len(h) * COVER_HEAD.line + 4 + len(t) * COVER_CELL.line for h, t in columns),
        default=0,
    )
    style = COVER_TITLE
    while True:  # a very long title gets smaller until it stays under the logo
        title = balance(doc.title, style, 600)
        height = (
            len(kicker) * COVER_KICKER.line
            + 18
            + len(title) * style.line
            + 24
            + len(subtitle) * COVER_TEXT.line
            + 44
            + column_height
            + 40
            + FOOTER.line
        )
        if height <= 1075 - 130 or style.size <= 20:
            break
        style = _smaller(style, style.size - 4)
    y = w.block(kicker, COVER_KICKER, MARGIN, 1075 - height)
    y = w.block(title, style, MARGIN, y + 18)
    y = w.block(subtitle, COVER_TEXT, MARGIN, y + 24) + 44
    for i, (heading, text) in enumerate(columns):
        x = MARGIN + i * (width + 20)
        w.rect(x, y, width, 1, WHITE, 0.7)
        w.block(text, COVER_CELL, x, w.block(heading, COVER_HEAD, x, y + 13) + 4)
    w.line(FOOTER_TEXT.upper(), FOOTER_DARK, MARGIN, 1075 - FOOTER.line)
    w.line_right(doc.month, FOOTER_DARK, 1075 - FOOTER.line)
    return w.page


def _contents(doc: BorekDocument, starts: list[int]) -> BorekPage:
    say = LABELS[doc.language]
    w = _Writer()
    w.page.images = [LOGO_DARK]
    kicker = f"{say['contents']} · {doc.report_type} {doc.month}"
    y = w.block(wrap(kicker, SMALL_CAPS, TITLE_WIDTH), SMALL_CAPS, MARGIN, 48)
    y = w.block([say["contents"]], CONTENTS_TITLE, MARGIN, y + 10) + 36
    width = (WIDTH - 40) / 2

    left = y
    entries = [c.kicker for c in doc.chapters] + [say["conclusion"]]
    for i, (entry, start) in enumerate(zip(entries, starts, strict=True)):
        rule = 2 if i == 0 else 1
        w.rect(MARGIN, left, width, rule, HAIRLINE if i else INDIGO)
        left += rule + 13
        w.line(f"{i + 1:02}", ENTRY_NUMBER, MARGIN, left)
        page = f"{start:02}"
        w.line(page, ENTRY_PAGE, MARGIN + width - ENTRY_PAGE.width(page), left)
        left = w.block(wrap(entry, ENTRY, width - 80), ENTRY, MARGIN + 46, left) + 13
    w.rect(MARGIN, left, width, 1, HAIRLINE)

    x, inner = MARGIN + width + 40, width - 50
    sentences = [wrap(s, IN_SHORT, inner) for s in doc.in_short]
    basis = wrap(doc.basis, BASIS, inner)
    height = (
        46
        + IN_SHORT_LABEL.line
        + sum(14 + len(s) * IN_SHORT.line for s in sentences)
        + 37
        + len(basis) * BASIS.line
    )
    w.panel(x, y, width, height)
    top = y + 23
    w.line(say["in_short"].upper(), IN_SHORT_LABEL, x + 25, top)
    top += IN_SHORT_LABEL.line
    for lines in sentences:
        top = w.block(lines, IN_SHORT, x + 25, top + 14)
    w.rect(x + 25, top + 22, inner, 1, RULE)
    w.block(basis, BASIS, x + 25, top + 37)

    y = max(left + 1, y + height) + 56
    w.rect(MARGIN, y, WIDTH, 2, INDIGO)
    width = (WIDTH - 56) / 3
    for i, (label, text) in enumerate(
        [
            (say["publisher"], f"{COMPANY}\n{ADDRESS}"),
            (say["project_client"], f"{doc.project}\n{doc.client}"),
            (say["contact"], f"{PHONE}\n{WEBSITE}"),
        ]
    ):
        x = MARGIN + i * (width + 28)
        w.line(label.upper(), LABEL, x, y + 20)
        w.block(wrap(text, IMPRINT, width), IMPRINT, x, y + 20 + LABEL.line + 8)
    return w.page


def _chapter(doc: BorekDocument, index: int, left_out: list[int]) -> list[BorekPage]:
    chapter, say = doc.chapters[index], LABELS[doc.language]
    kicker = f"{index + 1:02} · {chapter.kicker}"

    def begin(w: _Writer) -> None:
        w.page.images = [LOGO_DARK]
        w.y = w.block(wrap(kicker, SMALL_CAPS, TITLE_WIDTH), SMALL_CAPS, MARGIN, 48)
        w.y = max(w.y + 10, 82.0) if w.pages[1:] else w.y + 10

    w = _Writer(begin)
    w.flow(balance(chapter.title, TITLE, TITLE_WIDTH), TITLE)
    if chapter.intro:
        w.y += 16
        w.flow(wrap(chapter.intro, INTRO, INTRO_WIDTH), INTRO)
    w.cards(chapter.cards)
    w.figures(chapter.figures)
    for table, more in zip(chapter.tables, left_out, strict=True):
        w.table(table, more, say["more"])
    w.takeaway(say["takeaway"], chapter.takeaway)
    if doc.note and index == len(doc.chapters) - 1:
        lines = wrap(doc.note, NOTE, WIDTH)
        w.y += 18
        w.ensure(min(len(lines), 4) * NOTE.line)
        w.flow(lines, NOTE)
    return w.pages


def _fitted(doc: BorekDocument, index: int) -> list[BorekPage]:
    """The pages of a chapter. For a `one_page` chapter the longest table (of equal ones the lowest)
    loses its last row until it all fits, and the page says how many are not shown. When even one
    row per table is too much, it goes on on a second page: text is never dropped without a
    word."""
    left_out = [0] * len(doc.chapters[index].tables)
    whole = pages = _chapter(doc, index, left_out)
    if not doc.chapters[index].one_page or len(pages) == 1 or not left_out:
        return pages
    doc = doc.model_copy(deep=True)
    tables = doc.chapters[index].tables
    while len(pages) > 1:
        longest = max(range(len(tables)), key=lambda i: (len(tables[i].rows), i))
        if len(tables[longest].rows) <= 1:
            return whole
        tables[longest].rows.pop()
        left_out[longest] += 1
        pages = _chapter(doc, index, left_out)
    return pages


def _closing(doc: BorekDocument) -> BorekPage:
    say, end = LABELS[doc.language], doc.conclusion
    w = _Writer()
    w.rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT, INDIGO)
    w.page.over = [LOGO_WHITE.model_copy(update={"y": 48.0})]
    kicker = f"{len(doc.chapters) + 1:02} · {say['conclusion']}"
    y = w.block([kicker.upper()], CLOSING_KICKER, MARGIN, 178) + 24
    width = (WIDTH - 28) / 2
    texts = [
        (wrap(text, style, width), style)
        for text, style in ((end.summary, CLOSING_TEXT), (end.ask, CLOSING_ASK))
        if text
    ]
    text_height = max((len(t) * s.line for t, s in texts), default=0)

    card = (WIDTH - 20) / 2
    cards = [
        (doc.manager, say["project_manager"], [WEBSITE]),
        (COMPANY, say["claim"], [ADDRESS, f"{PHONE} · {WEBSITE}"]),
    ]
    names = [wrap(name, CARD_NAME, card - 40) for name, _, _ in cards]
    card_height = 35.2 + max(map(len, names)) * CARD_NAME.line + 2 + CARD_ROLE.line + 10
    card_height += 2 * CARD_LINE.line
    last = balance(end.closing_line, CLOSING_LINE, 600) if end.closing_line else []
    footer = PAGE_HEIGHT - 48 - FOOTER.line
    cards_top = footer - 28 - card_height
    line_top = cards_top - (36 + len(last) * CLOSING_LINE.line + 23 if last else 0)

    style = CLOSING_TITLE
    headline = balance(end.headline, style, 600)
    while y + len(headline) * style.line + 28 + text_height > line_top - 24 and style.size > 16:
        style = _smaller(style, style.size - 4)
        headline = balance(end.headline, style, 600)
    y = w.block(headline, style, MARGIN, y) + 28
    for i, (lines, text_style) in enumerate(texts):
        w.block(lines, text_style, MARGIN + i * (width + 28), y)

    if last:
        w.rect(MARGIN, line_top, 600, 1, WHITE, 0.7)
        w.block(last, CLOSING_LINE, MARGIN, line_top + 23)
    for i, (_, role, details) in enumerate(cards):
        x = MARGIN + i * (card + 20)
        w.rect(x, cards_top, card, card_height, WHITE, 0.06)
        edge = 1.6
        for bx, by, bw, bh in (
            (x, cards_top, card, edge),
            (x, cards_top + card_height - edge, card, edge),
            (x, cards_top + edge, edge, card_height - 2 * edge),
            (x + card - edge, cards_top + edge, edge, card_height - 2 * edge),
        ):
            w.rect(bx, by, bw, bh, WHITE, 0.14)
        top = w.block(names[i], CARD_NAME, x + 19.6, cards_top + 17.6) + 2
        top = w.block([role], CARD_ROLE, x + 19.6, top) + 10
        w.block(details, CARD_LINE, x + 19.6, top)
    return w.page


def layout(doc: BorekDocument) -> list[BorekPage]:
    """Cover, contents, the chapters and the closing page."""
    chapters = [_fitted(doc, i) for i in range(len(doc.chapters))]
    starts, number = [], 3
    for pages in chapters:
        starts.append(number)
        number += len(pages)
    starts.append(number)
    placed = [_cover(doc), _contents(doc, starts), *(p for c in chapters for p in c), _closing(doc)]
    for i, page in enumerate(placed[1:], 2):
        closing = i == len(placed)
        style = FOOTER_DARK if closing else FOOTER
        top = PAGE_HEIGHT - (48 if closing else 36) - FOOTER.line
        w = _Writer()
        w.pages = [page]
        w.line(FOOTER_TEXT.upper(), style, MARGIN, top)
        w.line_right(f"{i:02}", style, top)
    return placed


# --- PDF ------------------------------------------------------------------------------------------


def _rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


def build_pdf(doc: BorekDocument, pages: list[BorekPage]) -> bytes:
    pdf = FPDF(unit="pt", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.set_margin(0)
    scale = pdf.w / PAGE_WIDTH
    used = {t.weight for p in pages for t in p.texts}
    for weight in used:
        pdf.add_font(f"Inter{weight}", "", str(FONT_DIR / FONT_FILES[weight]))
    pdf.set_title(clean(doc.title))
    pdf.set_author(COMPANY)
    pdf.set_lang(doc.language)

    def images(placed: list[PageImage]) -> None:
        for i in placed:
            height = i.h * scale if i.name == "cover" else 0  # logos keep their own proportions
            pdf.image(str(IMAGES[i.name]), x=i.x * scale, y=i.y * scale, w=i.w * scale, h=height)

    for page in pages:
        pdf.add_page()
        images(page.images)
        for r in page.rects:
            with pdf.local_context(fill_opacity=r.opacity):
                pdf.set_fill_color(*_rgb(r.fill))
                pdf.rect(r.x * scale, r.y * scale, r.w * scale, r.h * scale, style="F")
        images(page.over)
        for t in page.texts:
            with pdf.local_context(fill_opacity=t.opacity):
                pdf.set_font(f"Inter{t.weight}", size=t.size * scale)
                pdf.set_text_color(*_rgb(t.fill))
                pdf.set_char_spacing(t.spacing * scale)
                pdf.text(t.x * scale, t.y * scale, t.text)
        pdf.set_char_spacing(0)
    return bytes(pdf.output())
