"""Which requests for an offer are views in the audit log: opening it is, the page asking by itself
whether AI has finished is not (`?poll=true`). The extraction service is mocked: nothing here
reaches OpenAI."""

# ruff: noqa: F811

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select

from app.audit.models import AuditEvent
from app.preprojects import offer_reading
from app.preprojects.ai_extract import OfferReadError, OfferReadFailure
from tests.test_auth import HEADER
from tests.test_from_offer import API, World, _older, world  # noqa: F401
from tests.test_offer_on_record import add, record


async def ask(world: World, record_id: str, who: str = "am", poll: bool = True) -> httpx.Response:
    return await world.client.get(
        f"{API}/{record_id}/offer",
        headers={HEADER: str(world.ids[who])},
        params={"poll": "true"} if poll else {},
    )


async def status(world: World, record_id: str, **how: Any) -> str:
    response = await ask(world, record_id, **how)
    assert response.status_code == 200, response.text
    return response.json()["offer"]["status"]  # type: ignore[no-any-return]


async def views(world: World) -> int:
    async with world.sessions() as s:
        found = select(func.count()).where(AuditEvent.action == "offer.viewed")
        return await s.scalar(found) or 0


@pytest.fixture
def jobs(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Readings that were started. They run when the test says so."""
    read = offer_reading.read_in_background
    waiting: list[Any] = []

    async def later(offer_id: uuid.UUID, attempt: int) -> None:
        waiting.append(lambda: read(offer_id, attempt))

    monkeypatch.setattr(offer_reading, "read_in_background", later)
    return waiting


async def uploaded(world: World, existing: bool) -> str:
    if not existing:
        return str((await world.upload()).json()["id"])
    record_id = await record(world)
    assert (await add(world, record_id)).status_code == 201
    return record_id


@pytest.mark.parametrize("existing", [False, True], ids=["new record", "existing record"])
@pytest.mark.parametrize("fails", [False, True], ids=["read", "failed"])
async def test_asking_whether_it_is_finished_is_not_a_view(
    world: World, jobs: list[Any], existing: bool, fails: bool
) -> None:
    record_id = await uploaded(world, existing)
    assert await status(world, record_id, poll=False) == "reading"
    assert await views(world) == 1  # opened
    opened = (await ask(world, record_id)).json()
    for _ in range(4):
        assert (await ask(world, record_id)).json() == opened
    assert opened["offer"]["draft"] is None
    assert await views(world) == 1
    assert await status(world, record_id, who="manager", poll=False) == "reading"
    assert await views(world) == 2  # somebody else opened it

    if fails:
        world.result = OfferReadError(OfferReadFailure.TIMEOUT, "slow")
    before = {e.id for e in await world.audit()}
    await jobs[0]()
    assert await status(world, record_id) == ("failed" if fails else "draft")
    # The answer that brings the content is a view, also for whoever says it is none.
    assert await views(world) == (2 if fails else 3)
    after = [e.action for e in await world.audit() if e.id not in before]
    assert after == ["offer.read_failed" if fails else "offer.read"]
    seen = await views(world)
    await status(world, record_id, poll=False)
    assert await views(world) == seen + 1


async def test_asking_still_ends_an_interrupted_reading(world: World, jobs: list[Any]) -> None:
    record_id = await uploaded(world, existing=False)
    await _older(world)
    assert await status(world, record_id) == "failed"
    assert (await world.get(""))["items"][0]["offer_status"] == "failed"  # and it was saved
    assert await views(world) == 0


async def test_asking_shows_nothing_more(world: World, jobs: list[Any]) -> None:
    record_id = await uploaded(world, existing=False)
    for _ in range(2):  # while reading, and with the result
        for who in ("pm", "dev", "admin"):
            plain, poll = [await ask(world, record_id, who, poll=p) for p in (False, True)]
            assert poll.status_code == plain.status_code
            if plain.status_code == 200:
                assert poll.json() == plain.json()
        assert (await ask(world, record_id, "dev")).status_code == 403
        nobody = await world.client.get(f"{API}/{record_id}/offer?poll=true")
        assert nobody.status_code == 401
        if jobs:
            await jobs.pop()()
