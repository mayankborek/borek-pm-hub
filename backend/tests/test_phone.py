"""Phone numbers (BE-04): a real number for its country, written with + and the country code,
stored as E.164. Migration 0038 converts stored numbers or clears the ones that don't pass."""

import importlib.util
import re
from collections.abc import AsyncIterator
from pathlib import Path
from types import ModuleType

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.common.enums import GlobalRole
from app.common.validation import clean_phone
from app.reporting.models import Stakeholder
from app.users.models import User
from tests.conftest import make_project, make_user
from tests.test_auth import HEADER, build_app, client_for

MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0038_phone_e164.py"


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("+49 151 23456789", "+4915123456789"),  # Germany, mobile
        ("+49 (30) 901820-0", "+49309018200"),  # Germany, Berlin landline with separators
        ("+44 20 7946 0958", "+442079460958"),  # United Kingdom
        ("+1 (650) 253-0000", "+16502530000"),  # United States
        ("+91 98765 43210", "+919876543210"),  # India
        ("+4915123456789", "+4915123456789"),  # already E.164
        ("  +33 1 42 68 53 00  ", "+33142685300"),  # France, spaces around
    ],
)
def test_valid_numbers_are_stored_as_e164(typed: str, stored: str) -> None:
    assert clean_phone(typed) == stored


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_blank_means_no_number(blank: str | None) -> None:
    assert clean_phone(blank) is None


@pytest.mark.parametrize(
    ("typed", "message"),
    [
        ("0151 23456789", "Start with + and the country code"),  # national form, no country
        ("0049 151 23456789", "Start with + and the country code"),  # 00 instead of +
        ("123", "Start with + and the country code"),
        ("+++", "Enter a valid phone number for its country"),
        ("+49 123", "Enter a valid phone number for its country"),  # too short
        ("+49 151 2345 6789 0000", "Enter a valid phone number for its country"),  # too long
        ("+1 555", "Enter a valid phone number for its country"),
        ("+999 123456789", "Enter a valid phone number for its country"),  # no such country
        ("+1 800 FLOWERS", "Use digits, spaces and"),  # letters are never accepted
        ("call me", "Use digits, spaces and"),
    ],
)
def test_bad_numbers_are_refused_with_a_clear_message(typed: str, message: str) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        clean_phone(typed)


async def test_profile_answers_422_with_the_rule_for_the_field(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, GlobalRole.PM)

    response = await client.patch(
        "/api/v1/me/profile", headers={HEADER: str(user.id)}, json={"phone": "0151 23456789"}
    )

    assert response.status_code == 422
    details = response.json()["error"]["details"]
    assert details[0]["field"] == "phone"
    assert "Start with + and the country code" in details[0]["message"]


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_0038", MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_migration_converts_valid_numbers_and_clears_the_rest(
    session: AsyncSession,
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    pm.phone = "+49 151 23456789"  # valid, gets E.164
    loose = await make_user(session)
    loose.phone = "0151 23456789"  # no country code: cleared
    tidy = await make_user(session)
    tidy.phone = "+4915123456789"  # already fine: untouched, no audit
    nobody = await make_user(session)  # no phone: untouched
    project = await make_project(session, pm.id)
    good = Stakeholder(
        project_id=project.id, name="Good", phone="+44 20 7946 0958", created_by=pm.id
    )
    bad = Stakeholder(project_id=project.id, name="Bad", phone="+49 30 1", created_by=pm.id)
    session.add_all([good, bad])
    await session.flush()

    counts = await session.run_sync(lambda s: _migration().normalise_phones(s.connection()))

    assert counts["stakeholders"] == (1, 1)
    users = {u.id: u.phone for u in await session.scalars(select(User).execution_options(
        populate_existing=True
    ))}  # fmt: skip
    assert users[pm.id] == "+4915123456789"
    assert users[loose.id] is None
    assert users[tidy.id] == "+4915123456789"
    assert users[nobody.id] is None
    await session.refresh(good)
    await session.refresh(bad)
    assert (good.phone, bad.phone, bad.name) == ("+442079460958", None, "Bad")  # record kept

    cleared = {
        e.entity_id: e
        for e in await session.scalars(
            select(AuditEvent).where(AuditEvent.action.like("%.phone_cleared"))
        )
    }
    assert set(cleared) == {loose.id, bad.id}
    assert cleared[loose.id].action == "user.phone_cleared"
    assert cleared[loose.id].before == {"phone": "0151 23456789"}
    assert cleared[bad.id].action == "stakeholder.phone_cleared"
    assert cleared[bad.id].project_id == project.id
    assert cleared[bad.id].after is not None and cleared[bad.id].after["phone"] is None

    again = await session.run_sync(lambda s: _migration().normalise_phones(s.connection()))
    assert again["stakeholders"] == (0, 0)  # running it twice changes nothing
