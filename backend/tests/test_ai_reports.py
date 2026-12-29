"""Other (AI): Claude writes a report from the project data. The API is faked at the HTTP level, so
the requests are the ones the SDK really builds."""

# ruff: noqa: F811

import json
import re
from collections.abc import Callable, Iterator
from typing import Any

import anthropic
import httpx
import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.project_reports import ai
from tests.test_acceptance_defects import pdf_text
from tests.test_client_reports import SECRETS, client, fill, own, send, team  # noqa: F401
from tests.test_milestones import World, call, ok
from tests.test_pm_role_rest import world as world  # the fixture

ASK = {"kind": "other", "prompt": "Which milestones are at risk?"}
WRITTEN = {
    "title": "Milestones at risk",
    "sections": [
        {
            "heading": "Answer",
            "text": "One milestone is at risk.\n\nIt is due soon.",
            "table": None,
        },
        {
            "heading": "List",
            "text": "The open milestones.",
            "table": {"columns": ["Milestone", "Due"], "rows": [["Beta", "05.01.2027"], ["GA"]]},
        },
    ],
}


class FakeClaude:
    """Answers every request with `reply` and keeps what was asked."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.status = 200
        self.stop_reason = "end_turn"
        self.text = json.dumps(WRITTEN)

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        text = self.text
        if self.status != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": "x"}}
            return httpx2.Response(self.status, json=error)
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-6",
                "content": [{"type": "text", "text": text}] if text else [],
                "stop_reason": self.stop_reason,
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    def data(self) -> dict[str, Any]:
        text = self.requests[-1]["messages"][0]["content"]
        found = re.search(r"<project_data>\n(.*)\n</project_data>", text, re.S) or re.search(
            r"^PROJECT DATA \(as of [\d-]+\):\n(.*)$", text, re.M
        )
        assert found
        return json.loads(found.group(1))


@pytest.fixture
def claude(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeClaude]:
    fake = FakeClaude()
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test-key")

    def make() -> anthropic.AsyncAnthropic:
        transport = httpx2.MockTransport(fake)
        http = anthropic.DefaultAsyncHttpxClient(transport=transport)
        return anthropic.AsyncAnthropic(api_key="test-key", http_client=http, max_retries=0)

    monkeypatch.setattr(ai, "_client", make)
    yield fake


async def test_a_client_gets_a_report_written_only_from_what_they_may_see(
    client: httpx.AsyncClient, session: AsyncSession, world: World, claude: FakeClaude
) -> None:
    await fill(client, session, world)
    report = await ok(client, world.contact, "POST", own(world), ASK)
    assert report["title"] == "Milestones at risk"
    assert report["prompt"] == ASK["prompt"]
    assert [s["heading"] for s in report["content"]["written"]] == ["Answer", "List"]
    # one cell per column, whatever came back
    assert report["content"]["written"][1]["table"]["rows"][1] == ["GA", ""]

    asked = json.dumps(claude.requests[-1], ensure_ascii=False)
    assert ASK["prompt"] in asked
    for shown in ("Shown milestone", "Payment page", "Add Apple Pay", "Published words"):
        assert shown in asked
    for secret in SECRETS:
        assert secret not in asked
    assert {"project_status", "tasks", "milestones", "change_requests"} <= claude.data().keys()

    pdf = await call(client, world.contact, "GET", f"{own(world)}/{report['id']}/pdf")
    text = pdf_text(pdf.content)
    assert "One milestone is at risk." in text and "05.01.2027" in text

    await send(client, world, report, "project_manager")
    seen = await ok(client, world.pm, "GET", f"{team(world)}/{report['id']}")
    assert seen["content"] == report["content"]
    assert seen["prompt"] is None  # what the client typed stays theirs


async def test_editing_writes_the_report_again(
    client: httpx.AsyncClient, world: World, claude: FakeClaude
) -> None:
    report = await ok(client, world.contact, "POST", own(world), ASK | {"title": "Mine"})
    assert report["title"] == "Mine"
    changed = ASK | {"prompt": "Only the late ones", "version": report["version"]}
    edited = await ok(client, world.contact, "PUT", f"{own(world)}/{report['id']}", changed)
    assert (edited["prompt"], len(claude.requests)) == ("Only the late ones", 2)


async def test_a_team_report_from_internal_data_never_reaches_the_client(
    client: httpx.AsyncClient, session: AsyncSession, world: World, claude: FakeClaude
) -> None:
    await fill(client, session, world)
    internal = await ok(client, world.pm, "POST", team(world), ASK)
    assert internal["client_data"] is False
    assert "Secret risk" in json.dumps(claude.data())
    share = f"{team(world)}/{internal['id']}/share"
    body = {"version": internal["version"], "audiences": ["client"]}
    refused = await call(client, world.pm, "POST", share, body)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "INTERNAL_DATA")
    await ok(client, world.pm, "POST", share, body | {"audiences": ["manager"]})

    safe = await ok(client, world.pm, "POST", team(world), ASK | {"client_data": True})
    for secret in SECRETS:
        assert secret not in json.dumps(claude.data())
    await ok(
        client,
        world.pm,
        "POST",
        f"{team(world)}/{safe['id']}/share",
        {"version": safe["version"], "audiences": ["client"]},
    )
    shared = f"/client/projects/{world.project.id}/shared-reports/{safe['id']}"
    seen = await ok(client, world.contact, "GET", shared)
    assert seen["content"]["written"] and "prompt" not in seen


def _down(fake: FakeClaude) -> None:
    fake.status = 500


def _declined(fake: FakeClaude) -> None:
    fake.stop_reason, fake.text = "refusal", ""


def _cut(fake: FakeClaude) -> None:
    fake.stop_reason, fake.text = "max_tokens", '{"title": "x", "sect'


def _no_match(fake: FakeClaude) -> None:
    fake.stop_reason, fake.text = "schema_enforcement_failed", ""


@pytest.mark.parametrize(
    ("break_it", "status", "code"),
    [
        (_down, 503, "AI_UNAVAILABLE"),
        (_declined, 422, "AI_DECLINED"),
        (_cut, 503, "AI_UNAVAILABLE"),
        (_no_match, 503, "AI_UNAVAILABLE"),
    ],
)
async def test_nothing_is_saved_when_no_report_comes_back(
    client: httpx.AsyncClient,
    world: World,
    claude: FakeClaude,
    break_it: Callable[[FakeClaude], None],
    status: int,
    code: str,
) -> None:
    break_it(claude)
    failed = await call(client, world.contact, "POST", own(world), ASK)
    assert (failed.status_code, failed.json()["error"]["code"]) == (status, code)
    assert (await ok(client, world.contact, "GET", own(world)))["total"] == 0


async def test_the_daily_limit_counts_per_person(
    client: httpx.AsyncClient, world: World, claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "ai_reports_per_day", 1)
    await ok(client, world.contact, "POST", own(world), ASK)
    over = await call(client, world.contact, "POST", own(world), ASK)
    assert (over.status_code, over.json()["error"]["code"]) == (429, "AI_LIMIT")
    await ok(client, world.pm, "POST", team(world), ASK)


async def test_without_a_key_other_stays_a_report_of_free_notes(
    client: httpx.AsyncClient, world: World
) -> None:
    refused = await call(client, world.contact, "POST", own(world), ASK)
    assert (refused.status_code, refused.json()["error"]["code"]) == (503, "AI_UNAVAILABLE")
    options = f"/client/projects/{world.project.id}/report-options"
    assert (await ok(client, world.contact, "GET", options))["ai"] is False
    assert await ok(client, world.pm, "GET", f"{team(world)}/options") == {
        "ai": False,
        "ai_report": False,
        "can_generate": True,
    }
    notes = {"kind": "other", "title": "Our view", "summary": "Fine."}
    await ok(client, world.contact, "POST", own(world), notes)


@pytest.mark.parametrize(
    "body", [{"kind": "other"}, {"kind": "project_status", "prompt": "x"}, ASK | {"prompt": " "}]
)
async def test_a_prompt_belongs_to_other_and_is_not_empty(
    client: httpx.AsyncClient, world: World, claude: FakeClaude, body: dict[str, Any]
) -> None:
    assert (await call(client, world.contact, "POST", own(world), body)).status_code == 422
    assert not claude.requests
