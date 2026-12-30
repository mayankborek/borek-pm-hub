"""`POST /pre-projects/from-offer` (CR 1): the Pre-Project is created from the uploaded PDF and AI
reads it in the background. The extraction service is mocked: nothing here reaches OpenAI."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fpdf import FPDF
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.audit.models import AuditEvent
from app.common.enums import GlobalRole
from app.core import storage
from app.core.config import get_settings
from app.core.database import get_session
from app.preprojects import ai_extract, offer_reading
from app.preprojects.ai_extract import OfferReadError, OfferReadFailure, OfferReading
from app.preprojects.models import PreProject, ProjectOffer, ProjectOfferVersion
from app.preprojects.schemas import OfferExtraction
from app.projects.models import Project
from tests.conftest import make_user
from tests.test_auth import HEADER, build_app

API = "/api/v1/pre-projects"
Read = Callable[[bytes], Any]


def pdf(text_: str = "Offer") -> bytes:
    doc = FPDF()
    doc.set_creation_date(datetime(2026, 1, 1, tzinfo=UTC))
    doc.set_font("Helvetica", size=11)
    for page in (text_, "Second page"):
        doc.add_page()
        doc.multi_cell(0, 6, page)
    return bytes(doc.output())


FULL = OfferExtraction.model_validate(
    {
        "project_name": "Acme order portal",
        "client": "Acme GmbH",
        "phases": [{"name": "Build", "start": "2027-03-01", "end": "2027-04-30", "page": 1}],
        "milestones": [{"name": "Go-live", "due": "2027-04-30", "phase": "build", "page": 2}],
        "client_contacts": [{"name": "Kim Example", "role": "Key user"}],
    }
)


def reading(found: OfferExtraction = FULL) -> OfferReading:
    return OfferReading(found, 2, [], "gpt-6-luna", 1.5, 1200, 340)


class World:
    def __init__(self, client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]):
        self.client, self.sessions = client, sessions
        self.calls: list[bytes] = []
        self.result: Any = reading()
        self.during: Any = None  # awaited while "OpenAI" works
        self.ids: dict[str, uuid.UUID] = {}

    async def upload(
        self, who: str = "am", data: bytes | None = None, name: str = "Acme offer.pdf"
    ) -> httpx.Response:
        return await self.client.post(
            f"{API}/from-offer",
            headers={HEADER: str(self.ids[who])},
            files={"file": (name, pdf() if data is None else data, "application/pdf")},
        )

    async def get(self, path: str, who: str = "am") -> Any:
        response = await self.client.get(f"{API}{path}", headers={HEADER: str(self.ids[who])})
        assert response.status_code == 200, response.text
        return response.json()

    async def offer(self, record_id: str) -> Any:
        return (await self.get(f"/{record_id}/offer"))["offer"]

    async def count(self, model: Any) -> int:
        async with self.sessions() as s:
            return await s.scalar(select(func.count()).select_from(model)) or 0

    async def version(self) -> ProjectOfferVersion:
        async with self.sessions() as s:
            return (await s.scalars(select(ProjectOfferVersion))).one()

    async def audit(self) -> list[AuditEvent]:
        async with self.sessions() as s:
            rows = await s.scalars(
                select(AuditEvent)
                .where(AuditEvent.action.not_like("%.viewed"))
                .order_by(AuditEvent.at, AuditEvent.action.desc())
            )
            return list(rows)


@pytest_asyncio.fixture
async def world(
    session: AsyncSession, test_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[World]:
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    get_settings.cache_clear()
    engine = create_async_engine(test_db_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def own_session() -> AsyncIterator[AsyncSession]:
        async with sessions() as s:
            yield s

    app = build_app(session)
    app.dependency_overrides[get_session] = own_session
    monkeypatch.setattr(offer_reading, "get_sessionmaker", lambda: sessions)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        w = World(client, sessions)
        for name, role in {
            "am": GlobalRole.ACCOUNT_MANAGER,
            "manager": GlobalRole.MANAGER,
            "pm": GlobalRole.PM,
            "admin": GlobalRole.ADMIN,
            "dev": GlobalRole.DEVELOPER,
        }.items():
            w.ids[name] = (await make_user(session, role)).id
        await session.commit()

        async def read_offer(data: bytes) -> OfferReading:
            w.calls.append(data)
            if w.during:
                await w.during()
            if isinstance(w.result, BaseException):
                raise w.result
            return w.result  # type: ignore[no-any-return]

        monkeypatch.setattr(ai_extract, "read_offer", read_offer)
        yield w
    await engine.dispose()
    get_settings.cache_clear()


async def test_an_upload_creates_the_record_and_reads_it_afterwards(world: World) -> None:
    seen: dict[str, Any] = {}

    async def while_reading() -> None:
        listed = (await world.get(""))["items"][0]
        seen["list"] = (listed["offer_status"], listed["client_name"])
        seen["offer"] = await world.offer(listed["id"])
        async with world.sessions() as s:
            seen["open"] = await s.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND pid <> pg_backend_pid() AND state LIKE 'idle in transaction%'"
                )
            )

    world.during = while_reading
    data = pdf()
    response = await world.upload(data=data)
    assert response.status_code == 201, response.text
    record = response.json()
    assert (record["offer_status"], record["client_name"]) == ("reading", "Acme offer")
    assert record["account_manager"]["id"] == str(world.ids["am"])

    # Everybody sees the status meanwhile, and no transaction waits for OpenAI.
    assert seen["list"] == ("reading", "Acme offer")
    assert (seen["offer"]["status"], seen["offer"]["draft"]) == ("reading", None)
    assert seen["offer"]["reading"]["page_count"] == 2
    assert seen["open"] == 0

    offer = await world.offer(record["id"])
    assert (offer["status"], offer["form"], offer["can_send"]) == ("draft", None, True)
    draft = offer["draft"]
    assert (draft["client"], draft["start_date"]) == ("Acme GmbH", "2027-03-01")
    assert draft["milestones"][0]["phase"] == "Build"
    assert offer["reading"]["failure"] is None
    assert offer["versions"][0]["created_by"]["id"] == str(world.ids["am"])
    assert (await world.get(f"/{record['id']}"))["client_name"] == "Acme GmbH"

    version = await world.version()
    assert world.calls == [data]
    assert storage.path_for(version.storage_key or "").read_bytes() == data
    assert (version.file_name, version.size_bytes) == ("Acme offer.pdf", len(data))
    assert version.extraction is not None
    assert OfferExtraction.model_validate(version.extraction) == FULL  # as read, "build"
    assert version.extraction["reading"]["output_tokens"] == 340

    events = await world.audit()
    assert {e.action for e in events} >= {"pre_project.created", "offer.uploaded", "offer.read"}
    assert {e.actor_id for e in events if e.action != "pre_project.listed"} == {world.ids["am"]}
    assert await world.count(Project) == 0


async def test_who_may_upload(world: World) -> None:
    for who in ("pm", "admin", "dev"):
        assert (await world.upload(who)).status_code == 403
    assert (await world.client.post(f"{API}/from-offer")).status_code == 401
    assert (await world.count(PreProject), world.calls) == (0, [])
    by_manager = await world.upload("manager")
    assert by_manager.status_code == 201
    assert by_manager.json()["account_manager"] is None


@pytest.mark.parametrize(
    ("name", "data", "status"),
    [
        ("offer.docx", b"x", 415),
        ("offer", b"x", 415),
        ("offer.pdf", b"", 422),
        ("offer.pdf", b"x" * (1024 * 1024 + 1), 413),
    ],
    ids=["word", "no-type", "empty", "large"],
)
async def test_a_refused_file_leaves_nothing_behind(
    world: World, tmp_path: Path, name: str, data: bytes, status: int
) -> None:
    assert (await world.upload(name=name, data=data)).status_code == status
    assert (await world.count(PreProject), list(tmp_path.iterdir()), world.calls) == (0, [], [])


async def test_an_offer_that_says_nothing_is_still_a_draft(world: World) -> None:
    world.result = reading(OfferExtraction())
    record = (await world.upload()).json()
    offer = await world.offer(record["id"])
    assert (offer["status"], offer["draft"]["client"]) == ("draft", None)
    assert offer["draft"]["phases"] == []
    assert (await world.get(f"/{record['id']}"))["client_name"] == "Acme offer"


@pytest.mark.parametrize(
    ("error", "failure", "message"),
    [
        (OfferReadError(OfferReadFailure.UNREADABLE), "unreadable", "This file could not be read"),
        (OfferReadError(OfferReadFailure.RATE_LIMITED), "rate_limited", "AI could not read"),
        (OfferReadError(OfferReadFailure.NOT_CONFIGURED), "not_configured", "AI could not read"),
        (RuntimeError("secret content"), "interrupted", "AI could not read"),
    ],
    ids=["unreadable", "rate-limit", "no-key", "unexpected"],
)
async def test_a_failure_keeps_everything_and_can_be_repeated(
    world: World,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
    failure: str,
    message: str,
) -> None:
    world.result = error
    first = await world.upload()
    assert first.status_code == 201
    record_id = first.json()["id"]
    offer = await world.offer(record_id)
    assert (offer["status"], offer["draft"]) == ("failed", None)
    assert offer["reading"]["failure"] == failure
    assert offer["reading"]["message"].startswith(message)
    key = (await world.version()).storage_key or ""
    assert storage.path_for(key).is_file()
    failed = [e for e in await world.audit() if e.action == "offer.read_failed"]
    assert [(e.actor_id, (e.after or {})["failure"]) for e in failed] == [
        (world.ids["am"], failure)
    ]
    assert "secret content" not in caplog.text

    world.result = reading()  # the same file again: the same record, read once more
    second = await world.upload()
    assert (second.status_code, second.json()["id"]) == (200, record_id)
    assert (await world.offer(record_id))["status"] == "draft"
    assert (await world.version()).storage_key == key
    assert (await world.count(PreProject), len(world.calls)) == (1, 2)


async def test_repeated_submissions_give_one_record(world: World, tmp_path: Path) -> None:
    world.during = lambda: asyncio.sleep(0.3)
    answers = await asyncio.gather(*(world.upload() for _ in range(4)))
    assert sorted(a.status_code for a in answers) == [200, 200, 200, 201]
    assert len({a.json()["id"] for a in answers}) == 1
    assert (await world.upload()).status_code == 200  # also once it is a draft
    assert (await world.count(PreProject), await world.count(ProjectOffer)) == (1, 1)
    assert (len(world.calls), len(list(tmp_path.iterdir()))) == (1, 1)


async def test_different_offers_and_people_get_their_own_record(world: World) -> None:
    answers = await asyncio.gather(
        world.upload(data=pdf("One")),
        world.upload(data=pdf("Two")),
        world.upload("manager", data=pdf("One")),
    )
    assert [a.status_code for a in answers] == [201, 201, 201]
    assert len({a.json()["code"] for a in answers}) == 3


async def _older(world: World) -> None:
    async with world.sessions() as s:
        await s.execute(
            update(ProjectOffer).values(updated_at=datetime.now(UTC) - timedelta(minutes=6))
        )
        await s.commit()


async def test_an_interrupted_reading_does_not_stay_in_reading(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def server_stops(offer_id: uuid.UUID, attempt: int) -> None:
        jobs.append((offer_id, attempt))

    jobs: list[tuple[uuid.UUID, int]] = []
    read = offer_reading.read_in_background
    monkeypatch.setattr(offer_reading, "read_in_background", server_stops)
    record_id = (await world.upload()).json()["id"]
    assert (await world.offer(record_id))["status"] == "reading"  # it may still be running

    await _older(world)
    assert (await world.get(""))["items"][0]["offer_status"] == "failed"
    assert (await world.offer(record_id))["reading"]["failure"] == "interrupted"

    # The next attempt starts; the first one, should it still come back, changes nothing.
    assert (await world.upload()).status_code == 200
    assert len(jobs) == 2 and jobs[0] != jobs[1]
    await read(*jobs[0])
    assert (await world.offer(record_id))["status"] == "reading"
    await read(*jobs[1])
    assert (await world.offer(record_id))["status"] == "draft"
    assert len(world.calls) == 1


async def test_a_result_that_comes_too_late_is_dropped(world: World) -> None:
    async def given_up() -> None:
        await _older(world)
        await world.get("")

    world.during = given_up
    record = (await world.upload()).json()
    offer = await world.offer(record["id"])
    assert (offer["status"], offer["draft"]) == ("failed", None)
    assert (await world.get(f"/{record['id']}"))["client_name"] == "Acme offer"


async def test_a_reading_that_hangs_ends(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(offer_reading, "READ_LIMIT_SECONDS", 0.05)
    world.during = lambda: asyncio.sleep(30)
    record = (await world.upload()).json()
    assert (await world.offer(record["id"]))["reading"]["failure"] == "timeout"


async def test_storage_failures(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The database refuses: the stored file is removed again.
    with monkeypatch.context() as m:

        async def broken(*_: Any, **__: Any) -> None:
            raise RuntimeError("no database")

        m.setattr("app.preprojects.service._add_record", broken)
        with pytest.raises(RuntimeError):
            await world.upload()
    assert (await world.count(PreProject), list(tmp_path.iterdir())) == (0, [])

    # The file is gone when it should be read: failed, and a new upload brings it back.
    read = offer_reading.read_in_background

    async def after_losing_the_file(offer_id: uuid.UUID, attempt: int) -> None:
        for path in tmp_path.iterdir():
            path.unlink()
        await read(offer_id, attempt)

    with monkeypatch.context() as m:
        m.setattr(offer_reading, "read_in_background", after_losing_the_file)
        record_id = (await world.upload()).json()["id"]
    assert (await world.offer(record_id))["reading"]["failure"] == "file_missing"
    assert (await world.upload()).status_code == 200
    assert (await world.offer(record_id))["status"] == "draft"
    assert storage.path_for((await world.version()).storage_key or "").is_file()
