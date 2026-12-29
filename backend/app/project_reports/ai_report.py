"""The project data an AI report (type ai) is written from, and the report made of the answer.

`project_facts` is the one JSON object of the reports spec; nothing else goes to the AI. There are
two versions of it: what the client may see, or what the project's lead reads. Only this project;
no emails, effort, money, comments or files. Names of Borek people are in it (Project Manager; for
the team's own data also the team)."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.milestones import service as roadmap
from app.project_reports import ai
from app.project_reports.ai_context import build_facts
from app.project_reports.document import ProjectSource, figures, health_signals, with_source
from app.project_reports.models import ReportKind
from app.project_reports.schemas import ReportContent, ReportLanguage
from app.project_reports.texts import LEVEL, tr
from app.projects.models import Project, ProjectClientContact, ProjectMember
from app.users.models import User

MAX_CHARS = 120_000  # about 30,000 tokens; the lists are shortened to fit
TEXT = 1_000
MISSING = "not recorded"
STATE = {"on_track": "ok", "needs_attention": "warn", "needs_intervention": "bad"}


async def project_facts(
    session: AsyncSession, user: User, project: Project, source: ProjectSource, *, for_client: bool
) -> dict[str, Any]:
    """The caller has checked that the user may generate reports in this project. The lists come
    from `build_facts`, which decides what may be read."""
    read = (
        await build_facts(
            session, user, project, (None, None), for_client=for_client, max_chars=MAX_CHARS
        )
    ).data

    def items(part: str) -> list[dict[str, Any]]:
        return (read.get(part) or {}).get("items", [])

    acceptance = {
        m.code: m.completion_criteria
        for m in source.plan.milestones
        if m.client_visible or not for_client
    }
    tasks = read.get("tasks") or {}
    delivery = source.health.delivery
    facts: dict[str, Any] = {
        "project": project.name,
        "client": source.client or "Internal",
        "type": project.project_type,
        "project_manager": source.managers or MISSING,
        "start": project.start_date.isoformat() if project.start_date else MISSING,
        "target_end": project.target_end_date.isoformat() if project.target_end_date else MISSING,
        "as_of": roadmap.today().isoformat(),
        "description": read["project"].get("description") or MISSING,
        "progress_actual": source.progress,
        "phases": [
            {
                "name": p["name"],
                "start": p["start_date"],
                "end": p["end_date"],
                "status": p["status"],
                "progress": p.get("progress_percent"),
            }
            for p in items("phases")
        ],
        "milestones": [
            {
                "name": f"{m['code']} · {m['name']}",
                "due": m["due_date"],
                "state": "overdue" if m["state"] == "late" else m["state"],
                "acceptance": (acceptance.get(m["code"]) or MISSING)[:TEXT],
            }
            for m in items("milestones")
        ],
        "tasks": {
            "total": tasks.get("total", 0),
            "done": tasks.get("completed", 0),
            "overdue": tasks.get("overdue", 0),
        },
        "change_requests": [
            {"title": f"{r['code']} · {r['title']}", "status": REQUEST[r["status"]]}
            for r in items("change_requests")
        ],
    }
    if for_client:
        return facts
    facts["health"] = LEVEL[source.health.overall.level]
    facts["health_signals"] = [
        {"signal": name, "value": state, "why": why, "state": STATE[level.value]}
        for level, (name, state, why) in health_signals(source, "en")
    ]
    facts["progress_planned"] = source.health.schedule.planned_progress
    facts["tasks"]["blocked"] = delivery.on_hold
    facts["open_decisions"] = [f"{d.code} · {d.title}" for d, _ in source.decisions]
    team = await session.execute(
        select(User.name, ProjectMember.project_role)
        .join(ProjectMember, ProjectMember.user_id == User.id)
        .where(ProjectMember.project_id == project.id)
        .order_by(User.name)
    )
    facts["team"] = [f"{name} ({role.replace('_', ' ')})" for name, role in team.all()]
    contacts = await session.scalars(
        select(User.name)
        .join(ProjectClientContact, ProjectClientContact.user_id == User.id)
        .where(ProjectClientContact.project_id == project.id)
        .order_by(User.name)
    )
    facts["client_contacts"] = list(contacts)
    return facts


# The statuses of the spec from the words of the older reports.
REQUEST = {
    "Pending": "pending",
    "In review": "in_review",
    "Waiting for client": "waiting_for_client",
    "Accepted": "approved",
    "Declined": "declined",
}


async def write(
    source: ProjectSource,
    prompt: str,
    facts: dict[str, Any],
    language: ReportLanguage,
    *,
    for_client: bool,
) -> tuple[str, ReportContent]:
    """The title and the report. Contact, client, date and the figures in the list of reports are
    the app's, never the model's."""
    report = await ai.write_report(prompt, facts, language)
    document = with_source(source, language, ReportKind.AI, report.chapters, for_client=for_client)
    document.subtitle = report.subtitle or document.subtitle
    document.cover_columns = report.cover_columns or document.cover_columns
    document.in_short = report.in_short
    document.conclusion = report.conclusion
    return report.title, ReportContent(
        kpis=figures(source, language, for_client=for_client),
        written=ai.as_written(report, tr(language, "In short")),
        document=document,
    )
