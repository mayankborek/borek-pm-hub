"""Make sure one administrator, one PM and one developer account exist, with passwords, for
the password sign-in (AUTH_MODE=local or entra).

Safe to run on every start: it only creates what is missing. An account that already exists
(found by its email) is never touched: not its password, role, name or id. Without
--reset-passwords nothing existing is written at all. A fixed id that another person already
holds is not reused (the new account gets a fresh id), and one account that cannot be created is
reported and skipped, so it can never stop the API from starting.
Passwords come from the environment (never from the code); a missing or short password skips
that account.

  BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_PASSWORD   (default email admin@borek.test;
                                                      BOOTSTRAP_ADMIN_NAME sets the display name)
  BOOTSTRAP_MANAGER_EMAIL / BOOTSTRAP_MANAGER_PASSWORD   (default email qa.manager@borek.test)
  BOOTSTRAP_PM_EMAIL / BOOTSTRAP_PM_PASSWORD     (default email qa.pm@borek.test)
  BOOTSTRAP_DEV_EMAIL / BOOTSTRAP_DEV_PASSWORD   (default email qa.dev@borek.test)
  BOOTSTRAP_BREAKGLASS_EMAIL / BOOTSTRAP_BREAKGLASS_PASSWORD   (no default: skipped unless set)
      An emergency administrator with a password, for when Microsoft sign-in is broken. Use an
      address that is NOT a Microsoft account of the Borek tenant (it would be linked to
      Microsoft and lose its password). Keep the password in a safe place.

With AUTH_MODE=entra the administrator may have no password: set only BOOTSTRAP_ADMIN_EMAIL to
your Borek Microsoft email; the account is linked on your first Microsoft sign-in. Accounts
that are linked to Microsoft never get a password from this script.
  --reset-passwords   (explicit, never automatic) set the password of accounts that exist

The administrator is the first account of a real installation: it creates everyone else through
the admin screens. If that email already belongs to someone else, their role is left alone.

Run from the backend folder:  python -m scripts.bootstrap_users
"""

import argparse
import asyncio
import os
import uuid
from collections.abc import Mapping

from dotenv import dotenv_values
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import MIN_PASSWORD_LENGTH, hash_password
from app.common.enums import GlobalRole
from app.core.database import get_engine, get_sessionmaker
from app.users.models import User

# (id, display name, role, email variable, default email, password variable)
ACCOUNTS = [
    (
        uuid.UUID("00000000-0000-4000-8000-000000000020"),
        "Administrator",
        GlobalRole.ADMIN,
        "BOOTSTRAP_ADMIN_EMAIL",
        "admin@borek.test",
        "BOOTSTRAP_ADMIN_PASSWORD",
    ),
    (
        uuid.UUID("00000000-0000-4000-8000-000000000021"),
        "QA PM",
        GlobalRole.PM,
        "BOOTSTRAP_PM_EMAIL",
        "qa.pm@borek.test",
        "BOOTSTRAP_PM_PASSWORD",
    ),
    (
        uuid.UUID("00000000-0000-4000-8000-000000000022"),
        "QA Developer",
        GlobalRole.DEVELOPER,
        "BOOTSTRAP_DEV_EMAIL",
        "qa.dev@borek.test",
        "BOOTSTRAP_DEV_PASSWORD",
    ),
    (
        uuid.UUID("00000000-0000-4000-8000-000000000023"),
        "QA Manager",
        GlobalRole.MANAGER,
        "BOOTSTRAP_MANAGER_EMAIL",
        "qa.manager@borek.test",
        "BOOTSTRAP_MANAGER_PASSWORD",
    ),
    (
        uuid.UUID("00000000-0000-4000-8000-000000000024"),
        "Emergency Administrator",
        GlobalRole.ADMIN,
        "BOOTSTRAP_BREAKGLASS_EMAIL",
        "",
        "BOOTSTRAP_BREAKGLASS_PASSWORD",
    ),
]


async def ensure_accounts(
    session: AsyncSession, env: Mapping[str, str], reset_passwords: bool = False
) -> list[str]:
    """Create the missing accounts; returns one line per account saying what happened."""
    report: list[str] = []
    microsoft = env.get("AUTH_MODE", "").strip().lower() == "entra"
    for user_id, name, role, email_var, default_email, password_var in ACCOUNTS:
        email = env.get(email_var, default_email).strip().lower()
        password = env.get(password_var, "")
        if not email:
            report.append(f"skipped {email_var}: not set")
            continue
        try:
            async with session.begin_nested():
                report.extend(
                    await _ensure_one(
                        session,
                        env,
                        reset_passwords,
                        microsoft,
                        user_id,
                        name,
                        role,
                        email_var,
                        email,
                        password,
                        password_var,
                    )
                )
        except IntegrityError:
            report.append(f"skipped {email}: could not be created (conflicts with existing data)")
    await session.flush()
    return report


async def _ensure_one(
    session: AsyncSession,
    env: Mapping[str, str],
    reset_passwords: bool,
    microsoft: bool,
    user_id: uuid.UUID,
    name: str,
    role: GlobalRole,
    email_var: str,
    email: str,
    password: str,
    password_var: str,
) -> list[str]:
    report: list[str] = []
    user = await session.scalar(select(User).where(func.lower(User.email) == email))
    if user is None and await session.get(User, user_id) is not None:
        user_id = uuid.uuid4()  # the fixed id belongs to someone else: never reuse it
    if len(password) < MIN_PASSWORD_LENGTH:
        if microsoft and email_var == "BOOTSTRAP_ADMIN_EMAIL" and not password:
            if user is None:  # signs in with Microsoft; linked on the first sign-in
                session.add(
                    User(
                        id=user_id,
                        name=env.get("BOOTSTRAP_ADMIN_NAME", name).strip() or name,
                        email=email,
                        global_role=role.value,
                    )
                )
                report.append(f"created {email} ({role.value}), signs in with Microsoft")
            else:
                report.append(f"kept {email}")
            return report
        report.append(f"skipped {email}: set {password_var} ({MIN_PASSWORD_LENGTH}+ chars)")
        return report
    if user is not None and user.external_id is not None:
        report.append(f"kept {email}: signs in with Microsoft, no password")
        return report
    if user is None:
        session.add(
            User(
                id=user_id,
                name=env.get(email_var.replace("_EMAIL", "_NAME"), name).strip() or name,
                email=email,
                global_role=role.value,
                password_hash=hash_password(password),
            )
        )
        report.append(f"created {email} ({role.value})")
    elif reset_passwords:
        user.password_hash = hash_password(password)
        user.failed_login_count = 0
        user.locked_until = None
        user.token_version += 1  # a new password ends the sessions made with the old one
        report.append(f"password set for {email}")
    else:
        report.append(f"kept {email}")
    if user is not None and user.global_role != role.value:
        report.append(f"note: {email} has the role {user.global_role}, not {role.value}")
    return report


def read_environment() -> dict[str, str]:
    """backend/.env (when present, e.g. running outside Docker) overridden by real variables."""
    values = {k: v for k, v in dotenv_values(".env").items() if v is not None}
    return {**values, **os.environ}


async def main(reset_passwords: bool) -> None:
    async with get_sessionmaker()() as session, session.begin():
        for line in await ensure_accounts(session, read_environment(), reset_passwords):
            print(line)
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create the QA PM and developer accounts.")
    parser.add_argument("--reset-passwords", action="store_true")
    asyncio.run(main(parser.parse_args().reset_passwords))
