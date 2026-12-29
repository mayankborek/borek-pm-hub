"""The fixed wording of the reports in English and German. A report keeps the language it was
generated in: everyone it is shared with reads the same page."""

from collections.abc import Sequence
from datetime import date

from app.portfolio_health.schemas import HealthLevel, HealthReason, HealthReasonCode
from app.project_reports.models import ReportKind

DE = {
    # report types
    "Status report": "Statusbericht",
    "Weekly status report": "Wöchentlicher Statusbericht",
    "Milestone report": "Meilensteinbericht",
    "Steering summary": "Steering-Zusammenfassung",
    "AI report": "KI-Bericht",
    "Task report": "Aufgabenbericht",
    "Change request report": "Änderungsantragsbericht",
    "Project report": "Projektbericht",
    # the pages
    "Internal project": "Internes Projekt",
    "Project": "Projekt",
    "{start} to {end}": "{start} bis {end}",
    "{n} phase": "{n} Phase",
    "{n} phases": "{n} Phasen",
    "Figures from Borek Flow as of {day}. "
    "Progress counts done tasks against all tasks of the project.": (
        "Zahlen aus Borek Flow, Stand {day}. "
        "Der Fortschritt zählt erledigte Aufgaben gegen alle Aufgaben des Projekts."
    ),
    "Project status as of {day}{client}.": "Projektstatus zum {day}{client}.",
    "Milestones and phases as of {day}{client}.": "Meilensteine und Phasen zum {day}{client}.",
    "Summary for management as of {day}{client}.": (
        "Zusammenfassung für das Management zum {day}{client}."
    ),
    "Project data as of {day}{client}.": "Projektdaten zum {day}{client}.",
    " for {client}": " für {client}",
    "and": "und",
    "{n} more": "{n} weitere",
    "Written by AI from the Borek Flow project data on request: “{request}”.": (
        "Von KI aus den Projektdaten in Borek Flow geschrieben, auf Anfrage: „{request}“."
    ),
    "Reviewed by {name} before sharing.": "Vor der Weitergabe geprüft von {name}.",
    "Not reviewed yet.": "Noch nicht geprüft.",
    # figures
    "Progress": "Fortschritt",
    "Tasks done": "Erledigte Aufgaben",
    "Milestones reached": "Erreichte Meilensteine",
    "Overdue milestones": "Überfällige Meilensteine",
    "Open change requests": "Offene Änderungsanträge",
    "Tasks done · {percent} %, {late} overdue, {blocked} blocked": (
        "Aufgaben erledigt · {percent} %, {late} überfällig, {blocked} blockiert"
    ),
    "No tasks are recorded": "Es sind keine Aufgaben erfasst",
    "Milestones reached · none past its due date": ("Meilensteine erreicht · keiner überfällig"),
    "Milestones reached · {n} overdue": "Meilensteine erreicht · {n} überfällig",
    "{n} day": "{n} Tag",
    "{n} days": "{n} Tage",
    "To {code} · due {day}": "Bis {code} · fällig am {day}",
    "Since {code} was due · {day}": "Seit {code} fällig war · {day}",
    "To the target end · {day}": "Bis zum geplanten Ende · {day}",
    "Since the target end · {day}": "Seit dem geplanten Ende · {day}",
    # sentences of the chapters
    "{done} of {total} milestones reached.": "{done} von {total} Meilensteinen erreicht.",
    "{done} of {total} tasks and {reached} of {milestones} milestones are done.": (
        "{done} von {total} Aufgaben und {reached} von {milestones} Meilensteinen sind erledigt."
    ),
    "{n} change request still open.": "{n} Änderungsantrag noch offen.",
    "{n} change requests still open.": "{n} Änderungsanträge noch offen.",
    "Decisions needed: {codes}.": "Benötigte Entscheidungen: {codes}.",
    "{n} change request approved, {open} still open.": (
        "{n} Änderungsantrag genehmigt, {open} noch offen."
    ),
    "{n} change requests approved, {open} still open.": (
        "{n} Änderungsanträge genehmigt, {open} noch offen."
    ),
    "No change requests are recorded.": "Es sind keine Änderungsanträge erfasst.",
    "No milestone is past its due date.": "Kein Meilenstein ist überfällig.",
    "Past the due date: {codes}.": "Überfällig: {codes}.",
    "{phase} runs until {day}.": "{phase} läuft bis {day}.",
    "Done – {n} milestone reached": "Erledigt – {n} Meilenstein erreicht",
    "Done – {n} milestones reached": "Erledigt – {n} Meilensteine erreicht",
    "Done – no milestone reached yet": "Erledigt – noch kein Meilenstein erreicht",
    "Completed tasks: {n}.": "Abgeschlossene Aufgaben: {n}.",
    "Open – {n} point to settle": "Offen – {n} Punkt zu klären",
    "Open – {n} points to settle": "Offen – {n} Punkte zu klären",
    "Open – nothing to settle": "Offen – nichts zu klären",
    "Decisions: {codes}.": "Entscheidungen: {codes}.",
    "Change requests: {codes}.": "Änderungsanträge: {codes}.",
    "Overdue milestones: {codes}.": "Überfällige Meilensteine: {codes}.",
    "Overdue tasks: {n}.": "Überfällige Aufgaben: {n}.",
    "No decision, change request or overdue item is open.": (
        "Keine Entscheidung, kein Änderungsantrag und nichts Überfälliges ist offen."
    ),
    "{n} change request still needs a decision: {codes}.": (
        "{n} Änderungsantrag braucht noch eine Entscheidung: {codes}."
    ),
    "{n} change requests still need a decision: {codes}.": (
        "{n} Änderungsanträge brauchen noch eine Entscheidung: {codes}."
    ),
    "No change request waits for a decision.": "Kein Änderungsantrag wartet auf eine Entscheidung.",
    "No health signal needs attention.": "Kein Signal benötigt Aufmerksamkeit.",
    "{n} of {total} health signals needs attention.": (
        "{n} von {total} Signalen benötigt Aufmerksamkeit."
    ),
    "{n} of {total} health signals need attention.": (
        "{n} von {total} Signalen benötigen Aufmerksamkeit."
    ),
    "{n} decision is open.": "{n} Entscheidung ist offen.",
    "{n} decisions are open.": "{n} Entscheidungen sind offen.",
    "No decision is open.": "Keine Entscheidung ist offen.",
    "{n} decision is needed.": "{n} Entscheidung wird benötigt.",
    "{n} decisions are needed.": "{n} Entscheidungen werden benötigt.",
    "No decision is needed.": "Es wird keine Entscheidung benötigt.",
    "Decide on {codes}.": "Über {codes} entscheiden.",
    "{done} of {total} phases completed.": "{done} von {total} Phasen abgeschlossen.",
    "What needs attention": "Was Aufmerksamkeit benötigt",
    "Coming up": "Was als Nächstes kommt",
    "due {day}": "fällig am {day}",
    "Milestones and scope": "Meilensteine und Umfang",
    "Health and decisions": "Zustand und Entscheidungen",
    "Report": "Bericht",
    # conclusion
    "Next: {name}, due on {day}": "Als Nächstes: {name}, fällig am {day}",
    "Next: {name}, overdue since {day}": "Als Nächstes: {name}, überfällig seit {day}",
    "All milestones are reached": "Alle Meilensteine sind erreicht",
    "No milestones are recorded": "Es sind keine Meilensteine erfasst",
    "Needed from {who}: a decision on {codes}.": (
        "Benötigt von {who}: eine Entscheidung über {codes}."
    ),
    "the project lead": "der Projektleitung",
    "Nothing is needed from anyone at the moment.": "Aktuell wird von niemandem etwas benötigt.",
    "Finish {code}, it is overdue.": "{code} abschließen, der Termin ist überschritten.",
    "Reach {code} by {day}.": "{code} bis {day} erreichen.",
    "Review the result and close the project.": "Das Ergebnis prüfen und das Projekt abschließen.",
    "Add the milestones to the project plan.": "Die Meilensteine im Projektplan ergänzen.",
    "Status as of {day}": "Stand vom {day}",
    # health
    "The project is on track.": "Das Projekt ist im Plan.",
    "The project needs attention.": "Das Projekt benötigt Aufmerksamkeit.",
    "The project needs intervention.": "Im Projekt ist ein Eingreifen nötig.",
    "On track": "Im Plan",
    "Needs attention": "Benötigt Aufmerksamkeit",
    "Needs intervention": "Eingreifen nötig",
    "Reasons: {reasons}.": "Gründe: {reasons}.",
    "Nothing to flag": "Nichts zu melden",
    "Nothing needs attention.": "Nichts benötigt Aufmerksamkeit.",
    "the latest status report is red": "der letzte Statusbericht ist rot",
    "the latest status report is amber": "der letzte Statusbericht ist gelb",
    "the client is at risk": "der Kunde ist gefährdet",
    "the team has a blocker": "das Team hat einen Blocker",
    "the team has a blocker to discuss": "das Team hat einen Blocker zu besprechen",
    "overdue milestones ({n})": "überfällige Meilensteine ({n})",
    "progress is {n} points behind plan": "der Fortschritt liegt {n} Punkte hinter dem Plan",
    "no developer is assigned": "kein Entwickler ist zugewiesen",
    "tasks past due: {n}": "überfällige Aufgaben: {n}",
    "open attention items: {n}": "offene Punkte für das Management: {n}",
    "the client status is out of date": "der Kundenstatus ist veraltet",
    "the team status is out of date": "der Teamstatus ist veraltet",
    # health signals
    "Signal": "Signal",
    "Detail": "Detail",
    "Plan": "Plan",
    "Milestones": "Meilensteine",
    "Tasks": "Aufgaben",
    "Team": "Team",
    "Blockers": "Blocker",
    "Client": "Kunde",
    "Management attention": "Managementaufmerksamkeit",
    "Latest status report": "Letzter Statusbericht",
    "Milestones {done} done, {planned} planned by today": (
        "Meilensteine zu {done} erledigt, {planned} bis heute geplant"
    ),
    "Milestones {done} done, planned progress is not recorded": (
        "Meilensteine zu {done} erledigt, geplanter Fortschritt ist nicht erfasst"
    ),
    "Progress is not recorded": "Fortschritt ist nicht erfasst",
    "Overdue: {codes}": "Überfällig: {codes}",
    "None overdue": "Keine überfällig",
    "{open} open, {late} past due, {hold} on hold": (
        "{open} offen, {late} überfällig, {hold} pausiert"
    ),
    "No developer is assigned": "Kein Entwickler ist zugewiesen",
    "Status is out of date": "Status ist veraltet",
    "{n} open": "{n} offen",
    "Red": "Rot",
    "Amber": "Gelb",
    "Happy": "Zufrieden",
    "Neutral": "Neutral",
    "At risk": "Gefährdet",
    "Unknown": "Unbekannt",
    "No blockers": "Keine Blocker",
    "To discuss": "Zu besprechen",
    "Blocker": "Blocker",
    "Resolved": "Gelöst",
    # next milestone
    "The next milestone is {name}, due on {day}.": (
        "Der nächste Meilenstein ist {name}, fällig am {day}."
    ),
    "The next milestone is {name}. It was due on {day}.": (
        "Der nächste Meilenstein ist {name}. Er war am {day} fällig."
    ),
    "All milestones are done.": "Alle Meilensteine sind erledigt.",
    "No milestones are recorded.": "Es sind keine Meilensteine erfasst.",
    # sections
    "Health signals": "Signale zum Projektzustand",
    "Open decisions": "Offene Entscheidungen",
    "All milestones": "Alle Meilensteine",
    "Selected milestones": "Ausgewählte Meilensteine",
    "Phases": "Phasen",
    "Phase plan": "Phasenplan",
    "Decisions needed": "Benötigte Entscheidungen",
    "Overview": "Überblick",
    "Tasks by status": "Aufgaben nach Status",
    "Task detail": "Aufgaben im Detail",
    "Change requests": "Änderungsanträge",
    "Summary": "Zusammenfassung",
    "In short": "Kurz gesagt",
    # sentences in sections
    "No open decisions.": "Keine offenen Entscheidungen.",
    "No open change requests.": "Keine offenen Änderungsanträge.",
    "No decisions are needed.": "Es sind keine Entscheidungen nötig.",
    "No phases are recorded.": "Es sind keine Phasen erfasst.",
    "No milestones are left.": "Es sind keine Meilensteine mehr offen.",
    "No milestones match this period and filter.": (
        "Keine Meilensteine entsprechen diesem Zeitraum und Filter."
    ),
    "Nothing in this reporting period.": "Nichts in diesem Berichtszeitraum.",
    "Tasks completed from {start} to {end}: {n}.": (
        "Abgeschlossene Aufgaben vom {start} bis {end}: {n}."
    ),
    "Reporting period: {start} to {end}.": "Berichtszeitraum: {start} bis {end}.",
    "Showing {n} of {total} rows.": "{n} von {total} Zeilen werden angezeigt.",
    "Completed: {done} of {total} tasks. Overdue: {late}.": (
        "Abgeschlossen: {done} von {total} Aufgaben. Überfällig: {late}."
    ),
    "Open: {open} of {total} change requests. Accepted: {approved}. Declined: {declined}.": (
        "Offen: {open} von {total} Änderungsanträgen. Akzeptiert: {approved}. "
        "Abgelehnt: {declined}."
    ),
    # columns
    "Milestone": "Meilenstein",
    "Phase": "Phase",
    "Code": "Code",
    "Due date": "Fällig am",
    "State": "Status",
    "Acceptance criterion": "Abnahmekriterium",
    "Start": "Start",
    "End": "Ende",
    "Decision": "Entscheidung",
    "Decision needed": "Benötigte Entscheidung",
    "Type": "Art",
    "Owner": "Verantwortlich",
    "Change request": "Änderungsantrag",
    "Schedule impact": "Terminauswirkung",
    "Status": "Status",
    "Task": "Aufgabe",
    "Assignee": "Zugewiesen an",
    "Priority": "Priorität",
    "Due": "Fällig",
    "Request": "Antrag",
    "Submitted by": "Eingereicht von",
    "Submitted": "Eingereicht",
    "Size": "Größe",
    "Sprint": "Sprint",
    # values
    "Not recorded": "Nicht erfasst",
    "Not assigned": "Nicht zugewiesen",
    "Not assessed": "Nicht bewertet",
    "Unassigned": "Nicht zugewiesen",
    "No phase": "Keine Phase",
    "Done": "Erledigt",
    "Overdue": "Überfällig",
    "Late": "Verspätet",
    "Revised": "Überarbeitet",
    "In progress": "In Bearbeitung",
    "Planned": "Geplant",
    "Completed": "Abgeschlossen",
    "Not started": "Nicht begonnen",
    "Approved": "Genehmigt",
    "Waiting": "Ausstehend",
    "✓ Approved": "✓ Genehmigt",
    "Pending": "Ausstehend",
    "In review": "In Prüfung",
    "Waiting for client": "Wartet auf Kundenfreigabe",
    "Accepted": "Akzeptiert",
    "Declined": "Abgelehnt",
    "Highest": "Höchste",
    "High": "Hoch",
    "Medium": "Mittel",
    "Low": "Niedrig",
    "Lowest": "Niedrigste",
    "Major": "Groß",
    "Minor": "Klein",
}

WEEKLY = "Weekly status report"
REPORT_TYPE = {
    ReportKind.PROJECT_STATUS: "Status report",
    ReportKind.MILESTONES: "Milestone report",
    ReportKind.STEERING: "Steering summary",
    ReportKind.AI: "AI report",
    ReportKind.TASKS: "Task report",
    ReportKind.CHANGE_REQUESTS: "Change request report",
    ReportKind.OTHER: "Project report",
}
REQUEST_STATUS = {
    "pending": "Waiting",
    "in_review": "In review",
    "waiting_for_client": "Waiting for client",
    "approved": "✓ Approved",
    "declined": "Declined",
}
VERDICT = {
    HealthLevel.ON_TRACK: "The project is on track.",
    HealthLevel.NEEDS_ATTENTION: "The project needs attention.",
    HealthLevel.NEEDS_INTERVENTION: "The project needs intervention.",
}
LEVEL = {
    HealthLevel.ON_TRACK: "On track",
    HealthLevel.NEEDS_ATTENTION: "Needs attention",
    HealthLevel.NEEDS_INTERVENTION: "Needs intervention",
}
REASON = {
    HealthReasonCode.RAG_RED: "the latest status report is red",
    HealthReasonCode.CLIENT_AT_RISK: "the client is at risk",
    HealthReasonCode.BLOCKER: "the team has a blocker",
    HealthReasonCode.MILESTONE_LATE: "overdue milestones ({n})",
    HealthReasonCode.BEHIND_PLAN: "progress is {n} points behind plan",
    HealthReasonCode.RAG_AMBER: "the latest status report is amber",
    HealthReasonCode.BLOCKER_TO_DISCUSS: "the team has a blocker to discuss",
    HealthReasonCode.NO_DEVELOPER: "no developer is assigned",
    HealthReasonCode.TASKS_PAST_DUE: "tasks past due: {n}",
    HealthReasonCode.ATTENTION_ITEMS_OPEN: "open attention items: {n}",
    HealthReasonCode.CLIENT_STATUS_STALE: "the client status is out of date",
    HealthReasonCode.BLOCKER_STATUS_STALE: "the team status is out of date",
}


def tr(language: str, text: str, **values: object) -> str:
    """The text in the report's language; one without a translation stays as it is."""
    text = DE.get(text, text) if language == "de" else text
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text


MONTHS_DE = (
    "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split()
)


def day(value: date | None, language: str) -> str:
    """ "8 Jan 2027", in German "08.01.2027"."""
    if value is None:
        return tr(language, "Not recorded")
    return f"{value:%d.%m.%Y}" if language == "de" else f"{value.day} {value:%b %Y}"


def long_day(value: date, language: str) -> str:
    """ "8 January 2027", in German "8. Januar 2027"."""
    if language == "de":
        return f"{value.day}. {MONTHS_DE[value.month - 1]} {value.year}"
    return f"{value.day} {value:%B %Y}"


def count(language: str, n: int, one: str, many: str) -> str:
    """ "1 decision" or "3 decisions"."""
    return tr(language, one if n == 1 else many, n=n)


def listed(items: Sequence[str], language: str, most: int = 4) -> str:
    """ "A, B and C"; of a long list the first ones and how many more there are."""
    shown = list(items[:most])
    if len(items) > most:
        shown.append(tr(language, "{n} more", n=len(items) - most))
    if len(shown) < 2:
        return "".join(shown)
    return f"{', '.join(shown[:-1])} {tr(language, 'and')} {shown[-1]}"


def shorten(text: str, words: int) -> str:
    """At most so many words: whole sentences when some fit, else cut with an ellipsis."""
    found = text.split()
    if len(found) <= words:
        return text.strip()
    kept = found[:words]
    ends = [i for i, w in enumerate(kept) if len(w) > 3 and w.rstrip('"”“)')[-1:] in ".?"]
    if ends:
        return " ".join(kept[: ends[-1] + 1])
    return " ".join(kept).rstrip(",;:–-") + "…"


def reason(item: HealthReason, language: str) -> str:
    return tr(language, REASON[item.code], n=item.detail or "")


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:]
