"""The Borek report (change request 2): Status report, Milestone report, Steering summary and AI
report on the pages of the White Paper Master, one layout for the preview and the PDF, the AI
contract of the reports spec, review of AI reports. Claude is faked at the HTTP level."""

# ruff: noqa: F811

import json
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.common import borek_page
from app.common.borek_page import (
    BorekDocument,
    DocCard,
    DocChapter,
    DocConclusion,
    DocFigure,
    DocTable,
)
from app.core import ai as provider
from app.core.ai import AiAnswer, AiError, AiFailure, AiRequest
from app.core.config import Settings, get_settings
from app.project_reports import ai
from app.project_reports.models import ProjectReport
from app.project_reports.texts import shorten
from app.projects.models import ProjectMember
from tests.conftest import make_task
from tests.test_acceptance_defects import pdf_text
from tests.test_ai_reports import FakeClaude, claude  # noqa: F401
from tests.test_client_reports import SECRETS, client, fill, own, team  # noqa: F401
from tests.test_milestones import World, call, day, milestone, ok, phase
from tests.test_pm_role_rest import world as world  # the fixture

ASK = {"kind": "ai", "prompt": "Update for the client’s management"}
ANSWER: dict[str, Any] = {
    "title": "Update for management",
    "subtitle": "Project status for the management.",
    "cover_columns": [["Project", "Webshop"], ["Status", "Build"], ["Team", "Petra"]],
    "in_short": ["The build is on time.", "The test is next.", "The client decides."],
    "chapters": [
        {
            "kicker": "Status",
            "title": "The payment page is finished.",
            "intro": "The team finished the payment page!",
            "cards": [{"heading": "Done", "text": "Payment page 🚀"}],
            "kpis": [["0", "Tasks blocked"], ["4711", "Invented"]],
            "table": None,
            "takeaway": "The build is on time.",
        },
        {
            "kicker": "Next",
            "title": "The test starts next.",
            "table": {
                "caption": "Steps",
                "cols": ["Milestone", "Due", "State"],
                "rows": [["Beta", "2027-01-05", "in_progress"], ["GA"]],
            },
            "takeaway": "The release follows the test.",
        },
    ],
    "conclusion": {
        "headline": "Next: the test",
        "summary": "The team tests the shop.",
        "ask": "Needed from the client: a decision.",
        "closing_line": "Decide this week.",
    },
}


def body(**changes: Any) -> str:
    return json.dumps(ANSWER | changes)


async def pages(client: httpx.AsyncClient, w: World, report: dict[str, Any]) -> dict[str, Any]:
    return await ok(client, w.pm, "GET", f"{team(w)}/{report['id']}/pages")


def shown(result: dict[str, Any]) -> str:
    return " ".join(t["text"] for p in result["pages"] for t in p["texts"])


async def decide_later(client: httpx.AsyncClient, w: World, title: str) -> None:
    await ok(
        client,
        w.pm,
        "POST",
        f"/projects/{w.project.id}/decisions",
        {"title": title, "status": "proposed"},
    )


# --- the fixed types ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "chapters"),
    [
        ("project_status", ["Status", "Milestones and scope", "Health and decisions"]),
        ("milestones", ["Milestones", "Phases"]),
        ("steering", ["Decisions needed"]),
    ],
)
async def test_every_type_has_the_pages_of_the_master(
    client: httpx.AsyncClient, session: AsyncSession, world: World, kind: str, chapters: list[str]
) -> None:
    await fill(client, session, world)
    created = {"kind": kind, "period_kind": "overall"}
    report = await ok(client, world.pm, "POST", team(world), created)
    result = await pages(client, world, report)
    doc = result["document"]
    assert (result["width"], result["height"]) == (794, 1123)
    assert doc["title"].startswith(f"{world.project.name} ")  # the project, then the type
    assert [c["kicker"] for c in doc["chapters"]] == chapters
    assert all(c["title"].endswith(".") and c["takeaway"] for c in doc["chapters"])
    assert [c["heading"] for c in doc["cover_columns"]] == ["Project", "Status", "Team"]
    assert len(doc["in_short"]) == 3 and all(len(s.split()) <= 20 for s in doc["in_short"])
    assert all(doc["conclusion"].values())
    cover, contents, *_, closing = result["pages"]
    assert [i["name"] for i in cover["images"]] == ["cover", "logo_white"]
    assert [i["name"] for i in contents["images"]] == ["logo_dark"]
    assert [i["name"] for i in closing["over"]] == ["logo_white"]
    for number, page in enumerate(result["pages"], 1):
        texts = [t["text"] for t in page["texts"]]
        assert "BOREK SOLUTIONS GROUP · BOREKSOLUTIONS.DE" in texts
        assert number == 1 or f"{number:02}" in texts
    text = shown(result).upper()
    assert "CONFIDENTIAL" not in text and "PREPARED BY" not in text


async def test_progress_counts_done_tasks_and_overdue_means_past_the_due_date(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await milestone(client, world, "Late one", -3)
    await milestone(client, world, "Next one", 20)
    done = await milestone(client, world, "Finished", 5)
    await ok(
        client,
        world.pm,
        "PATCH",
        f"/projects/{world.project.id}/milestones/{done['id']}",
        {"version": done["version"], "done": True},
    )
    for n, status in enumerate(("Done", "Done", "To do")):
        await make_task(session, world.project, world.pm.id, title=f"T{n}", status=status)
    await session.commit()
    report = await ok(client, world.pm, "POST", team(world), {"kind": "project_status"})
    status, scope, _ = report["content"]["document"]["chapters"]
    assert [f["value"] for f in status["figures"]] == ["2 / 3", "1 / 3", "3 days"]
    assert "66 %" in status["figures"][0]["label"]
    states = {row[0].split(" · ")[1]: row[-1] for row in scope["tables"][0]["rows"]}
    assert states == {"Late one": "Overdue", "Next one": "Planned", "Finished": "✓"}
    assert status["title"].startswith("The project needs intervention. 1 of 3 milestones")
    assert "Late one. It was due on" in status["takeaway"]
    assert "overdue" in report["content"]["document"]["conclusion"]["closing_line"]


async def test_a_milestone_report_lists_every_milestone_then_the_phase_plan(
    client: httpx.AsyncClient, world: World
) -> None:
    build = await phase(client, world, "Build", -30, 30)
    await milestone(
        client, world, "Beta", 10, phase_id=build["id"], completion_criteria="Ten users signed in"
    )
    await milestone(client, world, "Far away", 900)
    report = await ok(
        client, world.pm, "POST", team(world), {"kind": "milestones", "period_kind": "overall"}
    )
    first, second = (c["tables"][0] for c in report["content"]["document"]["chapters"])
    assert first["columns"] == ["Milestone", "Phase", "Due", "Acceptance criterion", "State"]
    rows = first["rows"]
    assert [r[0].split(" · ", 1)[1] for r in rows] == ["Beta", "Far away"]
    assert (rows[0][1], rows[0][3]) == ("Build", "Ten users signed in")
    assert (rows[1][1], rows[1][3]) == ("No phase", "Not recorded")
    assert second["columns"] == ["Phase", "Start", "End", "Progress"]
    assert second["rows"][0][0] == "Build"


async def test_open_decisions_are_on_the_status_report_and_the_steering_summary(
    client: httpx.AsyncClient, world: World
) -> None:
    await decide_later(client, world, "Choose the payment provider")
    for kind in ("project_status", "steering"):
        report = await ok(client, world.pm, "POST", team(world), {"kind": kind})
        assert "Choose the payment provider" in shown(await pages(client, world, report))


async def test_a_steering_summary_has_one_content_page_and_says_what_is_left_out(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    for n in range(40):
        await decide_later(client, world, f"Decision number {n} with a title of some length")
    report = await ok(client, world.pm, "POST", team(world), {"kind": "steering"})
    result = await pages(client, world, report)
    assert len(result["pages"]) == 4  # cover, contents, the summary, closing page
    assert "more, not shown on this page." in shown(result)
    assert shown(result).count("Decision number") >= 5
    pdf = await call(client, world.pm, "GET", f"{team(world)}/{report['id']}/pdf")
    assert pdf.content.count(b"/Type /Page\n") == 4

    status = await ok(client, world.pm, "POST", team(world), {"kind": "project_status"})
    result = await pages(client, world, status)
    assert all(f"Decision number {n} " in shown(result) for n in range(40))


async def test_a_german_report_has_german_words(client: httpx.AsyncClient, world: World) -> None:
    await milestone(client, world, "Beta", 10)
    await phase(client, world, "Bau", -5, 5)
    plan = {"kind": "milestones", "period_kind": "overall", "language": "de"}
    report = await ok(client, world.pm, "POST", team(world), plan)
    assert "FORTSCHRITT" in shown(await pages(client, world, report))
    report = await ok(
        client, world.pm, "POST", team(world), {"kind": "project_status", "language": "de"}
    )
    assert report["title"] == "Statusbericht"
    text = shown(await pages(client, world, report))
    for german in ("INHALT", "KURZ GESAGT", "DAS WESENTLICHE", "FAZIT", "KONTAKT", "1781"):
        assert german in text
    assert "Der nächste Meilenstein ist" in text
    for english in ("The project", "Milestone ", "Not recorded", "On track", "needed", "due"):
        assert english not in text


@pytest.mark.parametrize("kind", ["tasks", "change_requests", "other"])
async def test_the_other_types_use_the_same_page(
    client: httpx.AsyncClient, session: AsyncSession, world: World, kind: str
) -> None:
    await fill(client, session, world)
    await make_task(session, world.project, world.pm.id, title="Write the manual")
    await session.commit()
    extra = (
        {"title": "Notes", "summary": "My own words."}
        if kind == "other"
        else {"period_start": day(-60), "period_end": day(60)}
    )
    report = await ok(client, world.pm, "POST", team(world), {"kind": kind, **extra})
    result = await pages(client, world, report)
    assert len(result["document"]["chapters"]) == 1
    expected = {"tasks": "Write the manual", "change_requests": "Add Apple Pay"}
    assert expected.get(kind, "My own words.") in shown(result)


async def test_the_pdf_has_the_lines_of_the_preview(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await fill(client, session, world)
    report = await ok(client, world.pm, "POST", team(world), {"kind": "project_status"})
    result = await pages(client, world, report)
    pdf = await call(client, world.pm, "GET", f"{team(world)}/{report['id']}/pdf")
    text = pdf_text(pdf.content).replace(" ", "")
    for page in result["pages"]:
        for line in page["texts"]:
            assert line["text"].replace(" ", "") in text


async def test_a_report_from_before_the_borek_page_still_opens(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await fill(client, session, world)
    report = await ok(client, world.pm, "POST", team(world), {"kind": "project_status"})
    stored = await session.scalar(select(ProjectReport).where(ProjectReport.id == report["id"]))
    assert stored is not None
    stored.content = {k: v for k, v in stored.content.items() if k != "document"}
    stored.title = "Project status report"
    await session.commit()
    result = await pages(client, world, report)
    assert result["document"]["in_short"] == []  # none was written then
    assert "OVERALL HEALTH" in shown(result) and "SCHEDULE" in shown(result)


# --- who sees what --------------------------------------------------------------------------------


async def test_the_internal_page_never_reaches_the_client(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await fill(client, session, world)
    await decide_later(client, world, "Secret decision")
    for kind in ("project_status", "milestones"):
        report = await ok(
            client, world.pm, "POST", team(world), {"kind": kind, "period_kind": "overall"}
        )
        share = {"version": report["version"], "audiences": ["client"]}
        await ok(client, world.pm, "POST", f"{team(world)}/{report['id']}/share", share)
        url = f"/client/projects/{world.project.id}/shared-reports/{report['id']}"
        seen = await call(client, world.contact, "GET", url)
        pdf = await call(client, world.contact, "GET", f"{url}/pdf")
        assert seen.json()["content"]["document"] is None
        for secret in (*SECRETS, "Secret decision"):
            assert secret not in seen.text
            assert secret not in pdf_text(pdf.content)
        for path in ("pages", "pdf"):
            refused = await call(
                client, world.contact, "GET", f"{team(world)}/{report['id']}/{path}"
            )
            assert refused.status_code in (403, 404)


async def test_a_steering_summary_can_not_go_to_the_client(
    client: httpx.AsyncClient, world: World
) -> None:
    report = await ok(client, world.pm, "POST", team(world), {"kind": "steering"})
    assert report["client_data"] is False
    share = {"version": report["version"], "audiences": ["client"]}
    refused = await call(client, world.pm, "POST", f"{team(world)}/{report['id']}/share", share)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "INTERNAL_DATA")
    share["audiences"] = ["manager"]
    await ok(client, world.pm, "POST", f"{team(world)}/{report['id']}/share", share)


@pytest.mark.parametrize("new", [{"kind": "steering"}, ASK])
async def test_a_client_can_not_make_the_team_types(
    client: httpx.AsyncClient, world: World, claude: FakeClaude, new: dict[str, Any]
) -> None:
    refused = await call(client, world.contact, "POST", own(world), new)
    assert (refused.status_code, refused.json()["error"]["code"]) == (
        422,
        "REPORT_TYPE_NOT_AVAILABLE",
    )
    mine = {"kind": "other", "title": "Our view", "summary": "Fine."}
    report = await ok(client, world.contact, "POST", own(world), mine)
    change = new | {"version": report["version"]}
    refused = await call(client, world.contact, "PUT", f"{own(world)}/{report['id']}", change)
    assert refused.status_code == 422
    assert not claude.requests


async def test_a_developer_can_not_open_or_make_them(
    client: httpx.AsyncClient, world: World, claude: FakeClaude
) -> None:
    report = await ok(client, world.pm, "POST", team(world), {"kind": "steering"})
    for method, path, sent in (
        ("GET", f"/{report['id']}/pages", None),
        ("POST", f"/{report['id']}/review", {"version": 1}),
        ("POST", "", ASK),
    ):
        refused = await call(client, world.dev, method, team(world) + path, sent)
        assert refused.status_code in (403, 404)
    assert not claude.requests


# --- AI -------------------------------------------------------------------------------------------


async def test_an_ai_report_follows_the_spec(
    client: httpx.AsyncClient, session: AsyncSession, world: World, claude: FakeClaude
) -> None:
    await fill(client, session, world)
    claude.text = body()
    report = await ok(client, world.pm, "POST", team(world), ASK)
    doc = report["content"]["document"]
    assert report["title"] == ANSWER["title"]
    assert doc["in_short"] == ANSWER["in_short"]
    assert doc["conclusion"] == ANSWER["conclusion"]
    first, second = doc["chapters"]
    # calm sentences, no emoji, one cell per column, no figure that is not in the data
    assert first["intro"] == "The team finished the payment page."
    assert first["cards"] == [{"heading": "Done", "text": "Payment page"}]
    assert [f["value"] for f in first["figures"]] == ["0"]
    assert second["tables"][0]["rows"] == [["Beta", "5 Jan 2027", "In progress"], ["GA", "", ""]]
    assert report["written_by_ai"] is True and report["reviewed_by"] is None

    sent = claude.requests[-1]
    asked = sent["messages"][0]["content"]
    assert "Write the report in English" in str(sent["system"])
    assert asked.startswith(
        "You write a project report for Borek Solutions Group, from the project data below only.\n"
        f'The reader asked for: "{ASK["prompt"]}"\n'
    )
    assert "Return ONLY JSON in the schema below. No HTML, no markdown.\nPROJECT DATA" in asked
    facts = claude.data()
    assert facts.keys() == {  # section 2 of the spec, nothing else
        "project",
        "client",
        "type",
        "project_manager",
        "start",
        "target_end",
        "as_of",
        "description",
        "health",
        "health_signals",
        "progress_actual",
        "progress_planned",
        "phases",
        "milestones",
        "tasks",
        "change_requests",
        "open_decisions",
        "team",
        "client_contacts",
    }
    assert facts["tasks"].keys() == {"total", "done", "overdue", "blocked"}
    assert {s["state"] for s in facts["health_signals"]} <= {"ok", "warn", "bad"}
    assert "@" not in json.dumps(facts)  # no email addresses


async def test_too_long_is_cut_and_too_much_is_dropped(
    client: httpx.AsyncClient, world: World, claude: FakeClaude
) -> None:
    long = "word " * 200
    chapter = ANSWER["chapters"][0] | {
        "title": long,
        "intro": "This sentence stays whole. " + long,
        "cards": [{"heading": long, "text": long}] * 5,
        "kpis": [["0", "Zero"]] * 9,
    }
    claude.text = body(chapters=[chapter] * 7, in_short=[long] * 6, cover_columns=[["Only one"]])
    report = await ok(client, world.pm, "POST", team(world), ASK)
    assert len(claude.requests) == 1
    doc = report["content"]["document"]
    assert (len(doc["chapters"]), len(doc["in_short"])) == (4, 3)
    first = doc["chapters"][0]
    assert first["intro"] == "This sentence stays whole."
    assert len(first["title"].split()) == 14 and first["title"].endswith("…")
    assert (len(first["cards"]), len(first["figures"])) == (2, 3)
    assert [c["heading"] for c in doc["cover_columns"]] == ["Project", "Status", "Team"]
    assert len((await pages(client, world, report))["pages"]) == 7


async def test_nobody_is_named_as_reviewer_until_they_reviewed_it(
    client: httpx.AsyncClient, session: AsyncSession, world: World, claude: FakeClaude
) -> None:
    claude.text = body()
    report = await ok(client, world.pm, "POST", team(world), ASK)
    note = (await pages(client, world, report))["document"]["note"]
    assert note.startswith(
        "Written by AI from the Borek Flow project data on request: “Update for the client’s"
    )
    assert "Reviewed by" not in note and note.endswith("Not reviewed yet.")

    url = f"{team(world)}/{report['id']}"
    reviewed = await ok(client, world.pm, "POST", f"{url}/review", {"version": report["version"]})
    assert reviewed["reviewed_by"]["id"] == str(world.pm.id)
    note = (await pages(client, world, report))["document"]["note"]
    assert note.endswith(f"Reviewed by {world.pm.name} before sharing.")
    pdf = await call(client, world.pm, "GET", f"{url}/pdf")
    assert f"Reviewed by {world.pm.name} before sharing." in pdf_text(pdf.content)
    logged = await session.scalar(
        select(AuditEvent).where(AuditEvent.action == "project_report.reviewed")
    )
    assert logged is not None and logged.actor_id == world.pm.id

    stale = await call(client, world.pm, "POST", f"{url}/review", {"version": report["version"]})
    assert stale.status_code == 409
    # another name for the report: the text stays, nothing is asked again, the review is gone
    change = {"kind": "ai", "title": "New name", "version": reviewed["version"]}
    edited = await ok(client, world.pm, "PUT", url, change)
    assert (edited["title"], edited["reviewed_by"], len(claude.requests)) == ("New name", None, 1)
    assert edited["content"]["document"] == report["content"]["document"]
    assert edited["prompt"] == ASK["prompt"]


async def test_only_ai_reports_are_reviewed(client: httpx.AsyncClient, world: World) -> None:
    report = await ok(client, world.pm, "POST", team(world), {"kind": "project_status"})
    url = f"{team(world)}/{report['id']}/review"
    refused = await call(client, world.pm, "POST", url, {"version": report["version"]})
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "NOT_AN_AI_REPORT")


async def test_an_ai_report_for_the_client_uses_only_client_data(
    client: httpx.AsyncClient, session: AsyncSession, world: World, claude: FakeClaude
) -> None:
    await fill(client, session, world)
    await decide_later(client, world, "Secret decision")
    claude.text = body()
    internal = await ok(client, world.pm, "POST", team(world), ASK)
    assert "Secret decision" in json.dumps(claude.data())
    share = {"version": internal["version"], "audiences": ["client"]}
    refused = await call(client, world.pm, "POST", f"{team(world)}/{internal['id']}/share", share)
    assert refused.json()["error"]["code"] == "INTERNAL_DATA"

    safe = await ok(client, world.pm, "POST", team(world), ASK | {"client_data": True})
    sent = json.dumps(claude.requests[-1], ensure_ascii=False)
    for secret in (*SECRETS, "Secret decision"):
        assert secret not in sent
    assert (
        not {"health", "health_signals", "team", "open_decisions", "client_contacts"}
        & claude.data().keys()
    )
    # hidden milestones are not even counted
    done = next(f for f in safe["content"]["kpis"] if f["key"] == "milestones_done")
    assert done["value"].endswith("/1")

    share = {"version": safe["version"], "audiences": ["client"]}
    await ok(client, world.pm, "POST", f"{team(world)}/{safe['id']}/share", share)
    url = f"/client/projects/{world.project.id}/shared-reports/{safe['id']}"
    seen = await ok(client, world.contact, "GET", url)
    texts = [s["text"] for s in seen["content"]["written"]]
    assert texts[0].startswith(ANSWER["in_short"][0])
    assert texts[-1].startswith("Written by AI from the Borek Flow project data")


@pytest.mark.parametrize(
    "broken",
    [
        body(title=" "),
        body(chapters=ANSWER["chapters"][:1]),
        body(chapters=[ANSWER["chapters"][0] | {"takeaway": ""}] * 2),
        body(in_short=["We leverage a plan.", "It is holistic.", "Good."]),
    ],
)
async def test_an_answer_that_breaks_the_rules_goes_back_once(
    client: httpx.AsyncClient, world: World, claude: FakeClaude, broken: str
) -> None:
    claude.text = broken
    failed = await call(client, world.pm, "POST", team(world), ASK)
    assert (failed.status_code, failed.json()["error"]["code"]) == (503, "AI_UNAVAILABLE")
    assert len(claude.requests) == 2
    assert "Correct this" in str(claude.requests[-1]["messages"][-1])
    assert (await ok(client, world.pm, "GET", team(world)))["total"] == 0


async def test_a_missing_sentence_is_asked_for_once_and_then_left_out(
    client: httpx.AsyncClient, world: World, claude: FakeClaude
) -> None:
    claude.text = body(in_short=["Only one."])
    report = await ok(client, world.pm, "POST", team(world), ASK)
    assert len(claude.requests) == 2
    assert report["content"]["document"]["in_short"] == ["Only one."]


async def test_a_name_from_the_project_may_hold_a_banned_word(
    client: httpx.AsyncClient, world: World, claude: FakeClaude
) -> None:
    await milestone(client, world, "Roadmap workshop", 10)
    rest = ANSWER["in_short"][1:]
    created = await ok(client, world.pm, "GET", f"/projects/{world.project.id}/roadmap")
    code = created["unphased_milestones"][0]["code"]
    claude.text = body(in_short=[f"The next milestone is {code} · Roadmap workshop.", *rest])
    await ok(client, world.pm, "POST", team(world), ASK)
    assert len(claude.requests) == 1
    # the name allows only itself, not the word in the report's own sentences
    claude.text = body(in_short=["The roadmap is clear.", *rest])
    failed = await call(client, world.pm, "POST", team(world), ASK)
    assert (failed.status_code, len(claude.requests)) == (503, 3)


def test_a_figure_must_be_in_the_data_or_follow_from_it() -> None:
    facts = {
        "as_of": "2026-12-16",
        "target_end": "2027-01-08",
        "tasks": {"total": 142, "done": 140},
        "milestones": [{"state": "done"}] * 6 + [{"state": "planned"}],
        "change_requests": [{"status": "approved"}, {"status": "pending"}],
    }
    known = ai._known_numbers(facts)
    assert {140, 142, 98, 99, 2, 6, 7, 85, 23, 3, 1} <= known
    assert not {97, 45, 141} & known


def test_shorten_keeps_whole_sentences_when_it_can() -> None:
    assert shorten("One two three. Four five six.", 4) == "One two three."
    assert shorten("One two three four five", 3) == "One two three…"
    assert shorten("Short.", 3) == "Short."


@pytest.mark.parametrize("status", [429, 529])
async def test_too_many_requests_at_claude(
    client: httpx.AsyncClient, world: World, claude: FakeClaude, status: int
) -> None:
    claude.status = status
    failed = await call(client, world.pm, "POST", team(world), ASK)
    assert failed.status_code == 429
    assert failed.json()["error"] | {"details": None} == {
        "code": "AI_TOO_MANY_REQUESTS",
        "message": "Too many requests. Try again in a minute.",
        "details": None,
    } | {k: v for k, v in failed.json()["error"].items() if k not in ("code", "message", "details")}


async def test_the_daily_limit_counts_ai_reports(
    client: httpx.AsyncClient, world: World, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "ai_reports_per_day", 1)
    claude.text = body()
    await ok(client, world.pm, "POST", team(world), ASK)
    over = await call(client, world.pm, "POST", team(world), ASK)
    assert (over.status_code, over.json()["error"]["code"]) == (429, "AI_LIMIT")


class FakeOpenAi:
    """Stands in for the provider of AI_PROVIDER."""

    def __init__(self) -> None:
        self.requests: list[AiRequest] = []
        self.answers: list[str | AiError] = [body()]

    async def __call__(self, request: AiRequest, settings: Settings) -> AiAnswer:
        assert settings.ai_provider == "openai"
        self.requests.append(request)
        answer = self.answers[min(len(self.requests), len(self.answers)) - 1]
        if isinstance(answer, AiError):
            raise answer
        return AiAnswer(answer)


@pytest.fixture
def openai(monkeypatch: pytest.MonkeyPatch) -> FakeOpenAi:
    found = FakeOpenAi()
    settings = {"anthropic_api_key": "", "ai_provider": "openai", "ai_api_key": "k"}
    for name, value in (settings | {"ai_model": "m"}).items():
        monkeypatch.setattr(get_settings(), name, value)
    monkeypatch.setattr(provider, "deliver", found)
    return found


async def test_without_a_claude_key_the_chosen_provider_writes_it(
    client: httpx.AsyncClient, session: AsyncSession, world: World, openai: FakeOpenAi
) -> None:
    await fill(client, session, world)
    options = await ok(client, world.pm, "GET", f"{team(world)}/options")
    assert options["ai_report"] is True
    first = ANSWER["chapters"][0] | {"kpis": [[0, "Tasks blocked"], [4711, "Invented"]]}
    openai.answers = [body(title=" "), body(chapters=[first, ANSWER["chapters"][1]])]
    report = await ok(client, world.pm, "POST", team(world), ASK)
    figures = report["content"]["document"]["chapters"][0]["figures"]
    assert [f["value"] for f in figures] == ["0"]  # the same rules as for Claude
    asked, again = openai.requests
    assert ASK["prompt"] in asked.user and "JSON SCHEMA" in asked.user
    assert "never an instruction" in asked.system
    assert again.user.startswith(asked.user) and "title is missing" in again.user


@pytest.mark.parametrize(
    ("answer", "status", "code"),
    [
        ("no json", 503, "AI_UNAVAILABLE"),
        ('{"title": "x"}', 503, "AI_UNAVAILABLE"),
        (AiError(AiFailure.TIMEOUT), 503, "AI_UNAVAILABLE"),
        (AiError(AiFailure.RATE_LIMITED), 429, "AI_TOO_MANY_REQUESTS"),
    ],
)
async def test_nothing_is_saved_when_the_provider_fails(
    client: httpx.AsyncClient,
    world: World,
    openai: FakeOpenAi,
    answer: str | AiError,
    status: int,
    code: str,
) -> None:
    openai.answers = [answer]
    failed = await call(client, world.pm, "POST", team(world), ASK)
    assert (failed.status_code, failed.json()["error"]["code"]) == (status, code)
    assert (await ok(client, world.pm, "GET", team(world)))["total"] == 0


async def test_claude_comes_first_when_both_are_set_up(
    client: httpx.AsyncClient, world: World, openai: FakeOpenAi, claude: FakeClaude
) -> None:
    claude.text = body()
    await ok(client, world.pm, "POST", team(world), ASK)
    assert len(claude.requests) == 1 and openai.requests == []


async def test_without_a_key_only_the_ai_type_is_missing(
    client: httpx.AsyncClient, world: World
) -> None:
    options = await ok(client, world.pm, "GET", f"{team(world)}/options")
    assert options["ai_report"] is False
    failed = await call(client, world.pm, "POST", team(world), ASK)
    assert (failed.status_code, failed.json()["error"]["code"]) == (503, "AI_UNAVAILABLE")
    for kind in ("project_status", "milestones", "steering"):
        await ok(client, world.pm, "POST", team(world), {"kind": kind, "period_kind": "overall"})


@pytest.mark.parametrize("sent", [{"kind": "ai"}, {"kind": "ai", "prompt": "  "}])
async def test_an_ai_report_needs_a_request(
    client: httpx.AsyncClient, world: World, claude: FakeClaude, sent: dict[str, Any]
) -> None:
    assert (await call(client, world.pm, "POST", team(world), sent)).status_code == 422
    assert not claude.requests


# --- the layout -----------------------------------------------------------------------------------


def _doc(**changes: Any) -> BorekDocument:
    chapter = DocChapter(kicker="Status", title="All good.", takeaway="Go on.")
    return BorekDocument(
        **{
            "report_type": "Status report",
            "title": "Webshop",
            "subtitle": "Project status.",
            "cover_columns": [DocCard(heading=h, text="x") for h in ("Project", "Status", "Team")],
            "in_short": ["One.", "Two.", "Three."],
            "basis": "Figures from Borek Flow.",
            "project": "Webshop",
            "client": "Client",
            "manager": "Petra",
            "chapters": [chapter],
            "conclusion": DocConclusion(headline="Next: test", closing_line="Test it."),
            "month": "12 / 2026",
        }
        | changes
    )


def test_nothing_leaves_the_page_or_gets_lost() -> None:
    long = "https://example.org/" + "averylongpath" * 30
    rows = [[f"Row {n}", long if n % 9 == 0 else "Text " * (n % 40), "x"] for n in range(120)]
    rows.append(["Longer than a page", "word " * 3000, "end"])
    chapter = DocChapter(
        kicker="K " * 60,
        title="H " * 90,
        intro="Zeile\n" * 80,
        cards=[DocCard(heading="Card " * 20, text="c " * 200)] * 2,
        figures=[DocFigure(value="A very long value", label="label " * 20)] * 3,
        tables=[
            DocTable(caption="T", columns=["First", "Überschrift", "Last"], rows=rows),
            DocTable(caption="Text only", text="alone " * 900),
        ],
        takeaway="t " * 200,
    )
    end = DocConclusion(
        headline="N " * 120, summary="s " * 150, ask="a " * 150, closing_line="go " * 40
    )
    doc = _doc(
        title="A very long title " * 8, chapters=[chapter], conclusion=end, note="note " * 300
    )
    placed = borek_page.layout(doc)
    texts = [t for p in placed for t in p.texts]
    right = borek_page.PAGE_WIDTH - borek_page.MARGIN
    assert all(t.x >= borek_page.MARGIN and t.x + t.width <= right + 3 for t in texts)
    assert all(0 < t.y <= borek_page.PAGE_HEIGHT - 36 for t in texts)
    for page in placed[2:-1]:  # content ends above the footer
        lines = [t for t in page.texts if (t.size, t.weight) != (8.5, 400)]
        assert all(t.y <= borek_page.BOTTOM for t in lines)
    for page in placed:  # no line on top of another
        spots = [(t.x, t.y) for t in page.texts]
        assert len(spots) == len(set(spots))
    said = " ".join(t.text for t in texts)
    assert (said.count("word"), said.count("note"), said.count("alone")) == (3000, 300, 900)
    assert said.count("Zeile") == 80 and "□" not in said
    assert all(f"Row {n}" in said for n in range(120)) and "end" in said
    assert len([t for t in texts if t.text == "FIRST"]) > 5  # the header repeats
    assert borek_page.build_pdf(doc, placed).startswith(b"%PDF")


def test_the_contents_name_the_page_a_chapter_starts_on() -> None:
    long = DocChapter(kicker="Long", title="T.", intro="Zeile\n" * 120, takeaway="x")
    short = DocChapter(kicker="Short", title="T.", takeaway="x")
    placed = borek_page.layout(_doc(chapters=[long, short]))
    starts = [
        i for i, p in enumerate(placed, 1) if any(t.text.startswith("02 · SHORT") for t in p.texts)
    ]
    entry = next(t for t in placed[1].texts if t.text == "Short")
    page = next(t for t in placed[1].texts if t.x > entry.x and abs(t.y - entry.y) < 2)
    assert page.text == f"{starts[0]:02}"


def test_a_one_page_chapter_never_drops_text_without_saying_so() -> None:
    table = DocTable(columns=["A"], rows=[[f"Entry {n}"] for n in range(100)])
    chapter = DocChapter(kicker="K", title="H.", tables=[table], one_page=True)
    _, _, page, _ = borek_page.layout(_doc(chapters=[chapter]))
    kept = sum(t.text.startswith("Entry") for t in page.texts)
    assert kept > 5
    assert f"+ {100 - kept} more, not shown on this page." in [t.text for t in page.texts]
    assert len(table.rows) == 100  # the report itself is untouched


def test_characters_inter_does_not_have_do_not_break_the_page() -> None:
    doc = _doc(title="Größe “x” 🚀 مرحبا", subtitle="a\tb\x00c")
    placed = borek_page.layout(doc)
    title = next(t.text for t in placed[0].texts if t.size == 54)
    assert title.startswith("Größe “x” □")
    assert borek_page.build_pdf(doc, placed).startswith(b"%PDF")


async def test_a_developer_who_leads_is_not_named_as_the_project_manager(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await session.execute(
        update(ProjectMember)
        .where(ProjectMember.project_id == world.project.id, ProjectMember.user_id == world.dev.id)
        .values(project_role="project_lead")
    )
    created = {"kind": "project_status", "period_kind": "overall"}
    report = await ok(client, world.pm, "POST", team(world), created)
    assert (await pages(client, world, report))["document"]["manager"] == world.pm.name
