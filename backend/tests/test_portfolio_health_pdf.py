"""Portfolio overview PDF (BE-08): the same projects and sections as the Project Health page."""

import re
import zlib

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import GlobalRole
from app.milestones.service import today
from app.users.models import User
from tests.conftest import make_user
from tests.test_auth import HEADER
from tests.test_portfolio_health_overview import API, World, call, client, world  # noqa: F401

URL = f"{API}/portfolio-health/pdf"
SECTIONS = (
    b"01  Summary",
    b"02  Projects and health",
    b"03  Roadmap",
    b"04  Client management",
    b"05  Team management",
    b"06  On-hold tasks",
    b"07  Needs management attention",
    b"08  Change requests",
)


def text(pdf: bytes) -> bytes:
    """All page content streams, inflated (windows-1252, as fpdf2 wrote them).

    The end-of-line before `endstream` stays in the match and `decompressobj` stops at the end of
    the zlib data: cutting `\r?\n` off with the pattern also cut a last data byte 0x0D (about 1 in
    256 streams), the page could not be inflated and its text was lost (flaky CI, 11.12.2026)."""
    out = b""
    for raw in re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        try:
            out += zlib.decompressobj().decompress(raw)
        except zlib.error:
            out += raw
    return out


async def download(http: httpx.AsyncClient, user: User, url: str = URL) -> bytes:
    response = await http.get(url, headers={HEADER: str(user.id)})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    name = f"portfolio-overview-{today().isoformat()}.pdf"
    assert response.headers["content-disposition"] == f'attachment; filename="{name}"'
    assert response.content.startswith(b"%PDF")
    return response.content


async def test_the_manager_gets_every_section_and_project(
    client: httpx.AsyncClient,  # noqa: F811
    world: World,  # noqa: F811
) -> None:
    body = text(await download(client, world.manager))
    for heading in SECTIONS:
        assert heading in body, heading
    for expected in (
        b"Portfolio overview",
        b"All projects",
        b"Needs intervention",  # RED, worst first
        b"Late milestone M-01",
        b"Client at risk",
        b"1 task past due",  # AMB
        b"Wait for logo",  # on-hold task of RED
        b"No server",  # on-hold task of AMB
        b"Waiting on client",
        b"Decide on hosting",  # attention item
        b"Extra report",  # change request
        b"1 waiting for a decision",
    ):
        assert expected in body, expected
    assert body.index(b"(RED)") < body.index(b"(AMB)")  # worst first in the table
    # no money in this PDF (PMs download it too)
    for money in (b"Budget", b"budget", b"Spent", b"\x80"):
        assert money not in body


async def test_each_reader_sees_only_their_projects(
    client: httpx.AsyncClient,  # noqa: F811
    world: World,  # noqa: F811
) -> None:
    am = text(await download(client, world.am))
    assert b"Wait for logo" in am  # RED: their client's project
    # the other projects here are internal, which Account Managers read (Mayank 11.12.2026)
    for internal in (b"No server", b"(AMB)", b"(OKK)"):
        assert internal in am, internal
    am_external = text(await download(client, world.am, f"{URL}?type=external"))
    assert b"(RED)" in am_external and b"(AMB)" not in am_external
    external = text(await download(client, world.manager, f"{URL}?type=external"))
    assert b"External" in external and b"(RED)" in external and b"(AMB)" not in external


async def test_a_pm_without_projects_gets_empty_sections(
    client: httpx.AsyncClient,  # noqa: F811
    session: AsyncSession,
    world: World,  # noqa: F811
) -> None:
    newcomer = await make_user(session, GlobalRole.PM)
    await session.commit()
    body = text(await download(client, newcomer))
    assert body.count(b"Nothing to show.") == 7  # every table section; the summary stays


async def test_other_roles_are_refused(
    client: httpx.AsyncClient,  # noqa: F811
    session: AsyncSession,
    world: World,  # noqa: F811
) -> None:
    admin = await make_user(session, GlobalRole.ADMIN)
    contact = await make_user(session, GlobalRole.CLIENT)
    await session.commit()
    for user in (world.dev, admin, contact):
        response = await client.get(URL, headers={HEADER: str(user.id)})
        assert response.status_code == 403


async def test_typographic_characters_do_not_break_the_pdf(
    client: httpx.AsyncClient,  # noqa: F811
    world: World,  # noqa: F811
) -> None:
    await call(
        client,
        world.lead,
        "POST",
        f"{API}/projects/{world.okk.id}/attention-items",
        {"text": "Agree “phase 2” – costs open…", "type": "nudge"},
    )
    body = text(await download(client, world.lead))
    assert "Agree “phase 2” – costs open…".encode("windows-1252") in body
