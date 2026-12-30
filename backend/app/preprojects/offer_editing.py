"""Editing the draft of an offer before it is sent (CR 1). Pure rules, no database.

What AI read may have gaps; `issues` lists them, and everything else to be done before the offer
can be sent. Saving an edit is stricter than reading: `apply` refuses it while the project name or
a date of a phase or milestone is missing, whether the edit was about them or not.
"""

from collections import Counter
from collections.abc import Sequence
from datetime import date

from app.core.errors import AppError
from app.preprojects.schemas import (
    DraftMilestone,
    DraftPhase,
    EditMilestone,
    EditPhase,
    OfferContact,
    OfferDraft,
    OfferEdit,
    OfferForm,
    OfferIssue,
)
from app.projects.schemas import MAX_DESCRIPTION

# The messages of CR 1, word for word.
PROJECT_NAME = "Add a project name."
PHASE_DATES = "Every phase needs a start and an end date, and the end can’t be before the start."
MILESTONE_DATE = "Every milestone needs a due date."
# Not in CR 1: the project can not be created without these.
CLIENT = "Add the client."
PROJECT_DATES = "The project can’t end before it starts."
LONG_TEXT = "Summary and description together can have at most 20,000 characters."
SAME_NAME = "Two phases have the same name."
OUTSIDE_PROJECT = "This date is outside the project period."


def project_description(form: OfferDraft | OfferForm) -> str | None:
    """The project has one text: the summary, then the description."""
    return "\n\n".join(t for t in (form.summary, form.description) if t) or None


def _reversed(start: date | None, end: date | None) -> bool:
    return start is not None and end is not None and end < start


def _same_names(names: Sequence[str]) -> list[int]:
    """The rows whose name an earlier row has already."""
    seen: set[str] = set()
    found = []
    for i, name in enumerate(names):
        if name and name.lower() in seen:
            found.append(i)
        seen.add(name.lower())
    return found


def _phase_dates(phases: Sequence[DraftPhase | EditPhase]) -> list[OfferIssue]:
    found = []
    for i, phase in enumerate(phases):
        if not phase.name:  # dropped when it is saved
            continue
        for name in ("start_date", "end_date"):
            if getattr(phase, name) is None:
                found.append((f"phases.{i}.{name}", "missing"))
        if _reversed(phase.start_date, phase.end_date):
            found.append((f"phases.{i}.end_date", "before_start"))
    return [OfferIssue(field=f, issue=issue, message=PHASE_DATES) for f, issue in found]


def _due_dates(milestones: Sequence[DraftMilestone | EditMilestone]) -> list[OfferIssue]:
    return [
        OfferIssue(field=f"milestones.{i}.due_date", issue="missing", message=MILESTONE_DATE)
        for i, m in enumerate(milestones)
        if m.title and m.due_date is None
    ]


def _no_name(draft: OfferDraft) -> list[OfferIssue]:
    if (draft.project_name or "").strip():
        return []
    return [OfferIssue(field="project_name", issue="missing", message=PROJECT_NAME)]


# --- before sending -------------------------------------------------------------------------------


def issues(draft: OfferDraft) -> list[OfferIssue]:
    """What keeps the draft from being sent; none: it is a complete `OfferForm`."""
    found = _no_name(draft)

    def add(field: str, issue: str, message: str) -> None:
        found.append(OfferIssue(field=field, issue=issue, message=message))

    if not (draft.client or "").strip():
        add("client", "missing", CLIENT)
    if _reversed(draft.start_date, draft.end_date):
        add("end_date", "before_start", PROJECT_DATES)
    if len(project_description(draft) or "") > MAX_DESCRIPTION:
        add("description", "too_long", LONG_TEXT)
    found += _phase_dates(draft.phases)
    for i in _same_names([p.name for p in draft.phases]):
        add(f"phases.{i}.name", "duplicate", SAME_NAME)
    found += _due_dates(draft.milestones)
    names = {p.name.lower() for p in draft.phases}
    for i, milestone in enumerate(draft.milestones):
        if milestone.phase and milestone.phase.lower() not in names:
            add(f"milestones.{i}.phase", "unknown_phase", _unknown_phase(milestone))
    return found


def warnings(draft: OfferDraft) -> list[OfferIssue]:
    """Dates to look at again. They never keep the draft from being sent, and are not changed."""
    start, end = draft.start_date, draft.end_date
    if _reversed(start, end):  # an issue already; nothing can be compared with it
        return []
    dates: list[tuple[str, date | None]] = []
    for i, phase in enumerate(draft.phases):
        dates.append((f"phases.{i}.start_date", phase.start_date))
        dates.append((f"phases.{i}.end_date", phase.end_date))
    for i, milestone in enumerate(draft.milestones):
        dates.append((f"milestones.{i}.due_date", milestone.due_date))
    return [
        OfferIssue(field=field, issue="outside_project", message=OUTSIDE_PROJECT)
        for field, day in dates
        if _reversed(start, day) or _reversed(day, end)
    ]


def _unknown_phase(milestone: DraftMilestone | EditMilestone) -> str:
    return f"Milestone “{milestone.title}”: the phase “{milestone.phase}” is not in the list."


# --- saving ---------------------------------------------------------------------------------------


def apply(draft: OfferDraft, edit: OfferEdit) -> OfferDraft:
    """The draft with the edit; only the fields that were sent change. 422 with every problem of the
    draft as it would be saved. The rows are counted as they were sent, and those of a list that was
    not sent as they are saved."""
    sent = edit.model_fields_set
    problems: list[OfferIssue] = []
    result = draft.model_copy(
        update={
            name: getattr(edit, name)
            for name in (
                "project_name",
                "client",
                "summary",
                "description",
                "start_date",
                "end_date",
            )
            if name in sent
        }
    )
    problems += _no_name(result)
    if sent & {"start_date", "end_date"} and _reversed(result.start_date, result.end_date):
        problems.append(OfferIssue(field="end_date", issue="before_start", message=PROJECT_DATES))
    if "client_contacts" in sent:
        result.client_contacts = [
            OfferContact(name=c.name, role=c.role) for c in edit.client_contacts if c.name
        ]

    before = Counter(p.name.lower() for p in draft.phases)
    renamed: dict[str, str] = {}
    if "phases" in sent:
        _refuse(_check_rows("phases", edit.phases, len(draft.phases)))
        problems += [
            OfferIssue(field=f"phases.{i}.name", issue="duplicate", message=SAME_NAME)
            for i in _same_names([p.name for p in edit.phases])
        ]
        phases = [p for p in edit.phases if p.name]
        result.phases = [
            DraftPhase(
                **p.model_dump(exclude={"saved_index"}),
                page=None if p.saved_index is None else draft.phases[p.saved_index].page,
            )
            for p in phases
        ]
        for p in phases:
            if p.saved_index is not None:
                old = draft.phases[p.saved_index].name.lower()
                if before[old] == 1:  # with two of the same name nobody can tell which was meant
                    renamed[old] = p.name
    problems += _phase_dates(edit.phases if "phases" in sent else draft.phases)
    names = {p.name.lower(): p.name for p in result.phases}

    if "milestones" in sent:
        problems += _check_rows("milestones", edit.milestones, len(draft.milestones))
        rows: list[DraftMilestone] = []
        for i, m in enumerate(edit.milestones):
            if not m.title:
                continue
            key = (m.phase or "").lower()
            if key and key not in names and key not in before:
                problems.append(
                    OfferIssue(
                        field=f"milestones.{i}.phase",
                        issue="unknown_phase",
                        message=_unknown_phase(m),
                    )
                )
            known = m.saved_index is not None and m.saved_index < len(draft.milestones)
            saved = draft.milestones[m.saved_index or 0] if known else None
            rows.append(
                DraftMilestone(
                    **m.model_dump(exclude={"saved_index", "phase"}),
                    # The name as sent, or the new name of a phase that was renamed. A removed
                    # phase leaves “No phase”.
                    phase=names.get(key) or renamed.get(key),
                    page=saved.page if saved else None,
                )
            )
        result.milestones = sorted(rows, key=lambda m: m.due_date or date.max)
    elif "phases" in sent:
        # The saved milestones speak of the old names, so a renaming comes first.
        result.milestones = [
            m.model_copy(
                update={"phase": renamed.get(m.phase.lower()) or names.get(m.phase.lower())}
            )
            if m.phase
            else m
            for m in draft.milestones
        ]
    problems += _due_dates(edit.milestones if "milestones" in sent else draft.milestones)
    _refuse(problems)
    return result


def _check_rows(
    field: str, rows: Sequence[EditPhase | EditMilestone], saved: int
) -> list[OfferIssue]:
    """Every `saved_index` is a row of the saved draft, used once."""
    used: set[int] = set()
    found = []
    for i, row in enumerate(rows):
        index = row.saved_index
        if index is None:
            continue
        if index >= saved or index in used:
            found.append(
                OfferIssue(
                    field=f"{field}.{i}.saved_index",
                    issue="unknown_row",
                    message="This row is not in the saved offer. Reload and try again.",
                )
            )
        used.add(index)
    return found


def _refuse(problems: list[OfferIssue]) -> None:
    if problems:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "The request is not valid.",
            [p.model_dump() for p in problems],
        )
