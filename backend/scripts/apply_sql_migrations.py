"""Run the SQL migrations of supabase/migrations/ that this database does not have yet.

New schema changes are SQL files there; the Alembic migrations end at 0054 and build everything
before them. So after every `alembic upgrade head`:  python -m scripts.apply_sql_migrations

Uses DATABASE_URL like the app and is safe to repeat: what was applied is kept in
supabase_migrations.schema_migrations, the table the Supabase CLI uses. A file is applied
completely or not at all. The hosted Supabase database is always skipped: there the files are
applied by hand, after approval.
"""

import asyncio
import re
from pathlib import Path

import asyncpg
from sqlalchemy.engine import URL, make_url

from app.core.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parent.parent
_FILE_NAME = re.compile(r"(\d{14})_(\w+)\.sql")
_LOCK = 20261229  # any fixed number: two starts at the same moment wait for each other


def is_supabase(url: URL) -> bool:
    host = (url.host or "").lower()
    return host.endswith((".supabase.co", ".supabase.com"))


def sql_folder(name: str) -> Path:
    """supabase/<name>: next to backend/ in the repository, mounted into /app in Docker."""
    for root in (BACKEND_DIR, BACKEND_DIR.parent):
        folder = root / "supabase" / name
        if folder.is_dir():
            return folder
    raise SystemExit(f"The folder supabase/{name} is missing.")


async def connect(url: URL) -> asyncpg.Connection:
    return await asyncpg.connect(
        user=url.username,
        password=url.password,
        host=url.host,
        port=url.port,
        database=url.database,
        ssl=url.query.get("ssl"),  # e.g. ?ssl=require; without it: encrypted if the server can
    )


def _with_record(path: Path) -> tuple[str, str]:
    """The version of a file, and its SQL with the note that it was applied, in one transaction."""
    match = _FILE_NAME.fullmatch(path.name)
    if match is None:
        raise SystemExit(f"{path.name}: name it <YYYYMMDDHHMMSS>_<name>.sql.")
    version, name = match.groups()
    sql = path.read_text(encoding="utf-8").rstrip()
    # A file that brings its own begin; ... commit; gets the note before its commit.
    sql = sql.removesuffix("commit;") if sql.endswith("\ncommit;") else f"begin;\n{sql}"
    note = (
        "insert into supabase_migrations.schema_migrations (version, name) "
        f"values ('{version}', '{name}');"
    )
    return version, f"{sql}\n;{note}\ncommit;"


async def apply(database_url: str) -> list[str]:
    """Returns the files applied now, oldest first."""
    url = make_url(database_url)
    if is_supabase(url):
        print("SQL migrations: skipped, the hosted Supabase database is migrated by hand.")
        return []
    files = sorted(sql_folder("migrations").glob("*.sql"))
    connection = await connect(url)
    try:
        await connection.execute("select pg_advisory_lock($1)", _LOCK)
        await connection.execute(
            "create schema if not exists supabase_migrations; "
            "create table if not exists supabase_migrations.schema_migrations "
            "(version text primary key, statements text[], name text)"
        )
        rows = await connection.fetch("select version from supabase_migrations.schema_migrations")
        done = {row["version"] for row in rows}
        applied = []
        for path in files:
            version, sql = _with_record(path)
            if version not in done:
                await connection.execute(sql)
                applied.append(path.name)
        return applied
    finally:
        await connection.close()  # also ends an open transaction and the lock


if __name__ == "__main__":
    names = asyncio.run(apply(get_settings().database_url))
    print(f"SQL migrations applied: {', '.join(names) or 'none, up to date'}.")
