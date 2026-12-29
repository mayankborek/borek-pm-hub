import asyncio
from pathlib import Path

import asyncpg
import pytest
from sqlalchemy.engine import make_url

from alembic import command
from alembic.script import ScriptDirectory
from scripts import apply_sql_migrations as sql_migrations
from tests.conftest import alembic_config, downgrade, upgrade


async def _run(url_text: str, *statements: str) -> list[list[tuple[object, ...]]]:
    url = make_url(url_text)
    connection = await asyncpg.connect(
        user=url.username,
        password=url.password,
        host=url.host,
        port=url.port,
        database=url.database,
    )
    try:
        results = []
        for statement in statements:
            results.append([tuple(row) for row in await connection.fetch(statement)])
        return results
    finally:
        await connection.close()


def test_a_database_at_0011_gets_the_security_migration_when_upgrading(test_db_url: str) -> None:
    """The dev instance sits at 0011, which never ran 0009: the merge revision must add it."""
    config = alembic_config(test_db_url)
    column = """SELECT count(*) FROM information_schema.columns
                WHERE table_name = 'users' AND column_name = 'token_version'"""
    downgrade(config, "base")  # 0009 is a sibling of 0011: only a rebuild leaves it out
    upgrade(config, "0011")
    try:
        before = asyncio.run(_run(test_db_url, column))[0]
        upgrade(config, "head")
        after = asyncio.run(_run(test_db_url, column))[0]
    finally:
        upgrade(config, "head")
    assert (before, after) == ([(0,)], [(1,)])


def test_existing_users_join_the_internal_organisation_when_upgrading(test_db_url: str) -> None:
    config = alembic_config(test_db_url)
    downgrade(config, "0014")
    try:
        asyncio.run(
            _run(
                test_db_url,
                "TRUNCATE users CASCADE",
                "INSERT INTO users (name, email, global_role) VALUES ('P', 'p@x', 'pm')",
            )
        )
        upgrade(config, "head")
        rows = asyncio.run(
            _run(
                test_db_url,
                """SELECT u.email, o.name, o.type FROM users u
                   JOIN organisations o ON o.id = u.organisation_id""",
            )
        )[0]
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, "TRUNCATE users, organisations CASCADE"))
    assert rows == [("p@x", "Borek Solutions Group", "internal")]


def test_project_creators_become_leads_when_upgrading(test_db_url: str) -> None:
    """Without this, a PM would lose their projects when PMs are limited to own projects."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE project_members, projects, users CASCADE"
    downgrade(config, "0012")
    try:
        asyncio.run(
            _run(
                test_db_url,
                wipe,
                """INSERT INTO users (id, name, email, global_role) VALUES
                   ('00000000-0000-4000-8000-0000000000a1', 'P', 'p@x', 'pm'),
                   ('00000000-0000-4000-8000-0000000000a2', 'D', 'd@x', 'developer')""",
                """INSERT INTO projects (id, code, name, created_by) VALUES
                   ('00000000-0000-4000-8000-0000000000b1', 'NOMEMBER', 'n',
                    '00000000-0000-4000-8000-0000000000a1'),
                   ('00000000-0000-4000-8000-0000000000b2', 'PLAIN', 'n',
                    '00000000-0000-4000-8000-0000000000a1'),
                   ('00000000-0000-4000-8000-0000000000b3', 'BYDEV', 'n',
                    '00000000-0000-4000-8000-0000000000a2')""",
                """INSERT INTO project_members (project_id, user_id, project_role) VALUES
                   ('00000000-0000-4000-8000-0000000000b2',
                    '00000000-0000-4000-8000-0000000000a1', 'developer')""",
            )
        )
        upgrade(config, "head")
        rows = asyncio.run(
            _run(
                test_db_url,
                """SELECT p.code, m.project_role FROM project_members m
                   JOIN projects p ON p.id = m.project_id ORDER BY p.code""",
            )
        )[0]
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, wipe))
    assert rows == [("NOMEMBER", "project_lead"), ("PLAIN", "project_lead")]


def test_projects_with_a_client_become_external_when_upgrading(test_db_url: str) -> None:
    """0020: the new rule "external = has a client" must hold for the projects already there."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE projects, users, organisations CASCADE"
    downgrade(config, "0019")
    try:
        asyncio.run(
            _run(
                test_db_url,
                wipe,
                """INSERT INTO users (id, name, email, global_role) VALUES
                   ('00000000-0000-4000-8000-0000000000a1', 'P', 'p@x', 'pm')""",
                """INSERT INTO organisations (id, name, type) VALUES
                   ('00000000-0000-4000-8000-0000000000c1', 'Acme', 'client')""",
                """INSERT INTO projects (code, name, created_by, client_organisation_id) VALUES
                   ('CLIENT', 'c', '00000000-0000-4000-8000-0000000000a1',
                    '00000000-0000-4000-8000-0000000000c1'),
                   ('OWN', 'o', '00000000-0000-4000-8000-0000000000a1', NULL)""",
            )
        )
        upgrade(config, "head")
        rows = asyncio.run(
            _run(
                test_db_url,
                "SELECT code, project_type, priority, category FROM projects ORDER BY code",
            )
        )[0]
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, wipe))
    assert rows == [("CLIENT", "external", "medium", None), ("OWN", "internal", "medium", None)]


def test_existing_offers_when_offers_become_locked(test_db_url: str) -> None:
    """0049: the project's offers are locked, those without a project are incomplete, and the
    audit log keeps what they were."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE audit_events, project_offers, pre_projects, projects, users CASCADE"
    user = "'00000000-0000-4000-8000-0000000000a1'"
    project = "'00000000-0000-4000-8000-0000000000b{}'"
    record = "'00000000-0000-4000-8000-0000000000d{}'"
    offers = [
        (record.format(1), "NULL", "draft"),
        (record.format(2), "NULL", "accepted"),
        (record.format(3), project.format(1), "accepted"),
        ("NULL", project.format(2), "draft"),
    ]
    statuses = "SELECT status FROM project_offers ORDER BY created_at"
    downgrade(config, "0048")
    try:
        asyncio.run(
            _run(
                test_db_url,
                wipe,
                "INSERT INTO users (id, name, email, global_role) "
                f"VALUES ({user}, 'P', 'p@x', 'pm')",
                *(
                    "INSERT INTO projects (id, code, name, created_by) "
                    f"VALUES ({project.format(n)}, 'P{n}', 'n', {user})"
                    for n in (1, 2)
                ),
                *(
                    "INSERT INTO pre_projects (id, code, client_name, status, created_by) "
                    f"VALUES ({record.format(n)}, 'PP-000{n}', 'c', 'New', {user})"
                    for n in (1, 2, 3)
                ),
                *(
                    "INSERT INTO project_offers (pre_project_id, project_id, status, created_by) "
                    f"VALUES ({pre}, {pro}, '{status}', {user})"
                    for pre, pro, status in offers
                ),
            )
        )
        upgrade(config, "head")
        after, audit = asyncio.run(
            _run(
                test_db_url,
                statuses,
                "SELECT before->>'status', after->>'status' FROM audit_events ORDER BY 1, 2",
            )
        )
        downgrade(config, "0048")
        back = asyncio.run(_run(test_db_url, statuses))[0]
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, wipe))
    assert after == [("incomplete",), ("incomplete",), ("accepted",), ("locked",)]
    assert audit == [("accepted", "incomplete"), ("draft", "incomplete"), ("draft", "locked")]
    assert back == [("draft",), ("draft",), ("accepted",), ("draft",)]


def test_models_and_migrations_are_in_sync(test_db_url: str) -> None:
    """Fails if a model changed without a new SQL migration in supabase/migrations."""
    command.check(alembic_config(test_db_url))


def test_there_is_exactly_one_migration_head(test_db_url: str) -> None:
    """Two branches that both add a migration after the same one leave two heads, and then
    `alembic upgrade head` (run when the app starts) refuses to run. If this fails, create a
    merge migration: `alembic merge -m "merge heads" <head1> <head2>`."""
    heads = ScriptDirectory.from_config(alembic_config(test_db_url)).get_heads()
    assert len(heads) == 1, f"several migration heads: {heads}"


def _status_board_setup(test_db_url: str, pm: str, project: str) -> None:
    asyncio.run(
        _run(
            test_db_url,
            "TRUNCATE project_status_board, projects, users CASCADE",
            f"INSERT INTO users (id, name, email, global_role) VALUES ('{pm}', 'P', 'p@x', 'pm')",
            "INSERT INTO projects (id, code, name, created_by) "
            f"VALUES ('{project}', 'P', 'n', '{pm}')",
        )
    )


def test_status_board_table_keeps_one_valid_row_per_project(test_db_url: str) -> None:
    """0039 + 0040 (BE-02): the CHECK constraints reject unknown statuses, over-long texts and a
    half stamp (who without when), the project id is the key, and the table goes away again on
    downgrade."""
    config = alembic_config(test_db_url)
    pm, project = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000b1"
    insert = (
        "INSERT INTO project_status_board (project_id, client_status, client_reason, "
        f"blocker_status, blocker_note) VALUES ('{project}', {{}}, {{}}, {{}}, {{}})"
    )
    rejected = {
        "status": insert.format("'angry'", "NULL", "'no_blockers'", "NULL"),
        "blocker": insert.format("'happy'", "NULL", "'stuck'", "NULL"),
        "reason": insert.format("'happy'", f"'{'x' * 201}'", "'no_blockers'", "NULL"),
        "note": insert.format("'happy'", "NULL", "'blocker'", f"'{'x' * 1001}'"),
        "client stamp": "INSERT INTO project_status_board (project_id, client_updated_by) "
        f"VALUES ('{project}', '{pm}')",
        "blocker stamp": "INSERT INTO project_status_board (project_id, blocker_updated_at) "
        f"VALUES ('{project}', now())",
    }
    downgrade(config, "0038")
    upgrade(config, "head")
    try:
        _status_board_setup(test_db_url, pm, project)
        failures = {}
        for name, statement in rejected.items():
            try:
                asyncio.run(_run(test_db_url, statement))
                failures[name] = "accepted"
            except asyncpg.CheckViolationError:
                failures[name] = "rejected"
        asyncio.run(
            _run(
                test_db_url,
                "INSERT INTO project_status_board (project_id, client_updated_by, "
                f"client_updated_at) VALUES ('{project}', '{pm}', now())",
            )
        )
        try:
            asyncio.run(
                _run(test_db_url, insert.format("'happy'", "NULL", "'no_blockers'", "NULL"))
            )
            second = "accepted"
        except asyncpg.UniqueViolationError:
            second = "rejected"
        defaults = asyncio.run(
            _run(
                test_db_url,
                "SELECT client_status, blocker_status, version, blocker_updated_by IS NULL "
                "FROM project_status_board",
            )
        )[0]
        downgrade(config, "0038")
        table = asyncio.run(
            _run(test_db_url, "SELECT to_regclass('project_status_board') IS NULL")
        )[0]
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, "TRUNCATE project_status_board, projects, users CASCADE"))
    assert failures == dict.fromkeys(rejected, "rejected")
    assert second == "rejected"
    assert defaults == [("unknown", "no_blockers", 1, True)]
    assert table == [(True,)]


def test_status_board_rows_keep_their_saver_on_both_parts_when_upgrading(test_db_url: str) -> None:
    """0040 splits the single 0039 stamp: an existing row gets it on both parts; downgrading
    puts it back and drops rows that were never saved."""
    config = alembic_config(test_db_url)
    pm, project = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000b1"
    downgrade(config, "0039")
    try:
        _status_board_setup(test_db_url, pm, project)
        asyncio.run(
            _run(
                test_db_url,
                "INSERT INTO project_status_board (project_id, updated_by, updated_at) "
                f"VALUES ('{project}', '{pm}', '2026-12-01T10:00:00Z')",
            )
        )
        upgrade(config, "0040")
        stamps = asyncio.run(
            _run(
                test_db_url,
                "SELECT client_updated_by::text, blocker_updated_by::text, "
                "client_updated_at = blocker_updated_at, "
                "client_updated_at = '2026-12-01T10:00:00Z' FROM project_status_board",
            )
        )[0]
        downgrade(config, "0039")
        back = asyncio.run(_run(test_db_url, "SELECT updated_by::text FROM project_status_board"))[
            0
        ]
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, "TRUNCATE project_status_board, projects, users CASCADE"))
    assert stamps == [(pm, pm, True, True)]
    assert back == [(pm,)]


def test_blocked_tasks_get_the_other_category_when_upgrading(test_db_url: str) -> None:
    """0041 (BE-05): tasks blocked before the category existed get `other`, the rest none; a
    category without a blocked reason is refused."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE tasks, project_statuses, projects, users CASCADE"
    pm, project = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000b1"
    status = "00000000-0000-4000-8000-0000000000c1"
    downgrade(config, "0040")
    try:
        asyncio.run(
            _run(
                test_db_url,
                wipe,
                "INSERT INTO users (id, name, email, global_role) "
                f"VALUES ('{pm}', 'P', 'p@x', 'pm')",
                "INSERT INTO projects (id, code, name, created_by) "
                f"VALUES ('{project}', 'P', 'n', '{pm}')",
                "INSERT INTO project_statuses (id, project_id, name, category, position) "
                f"VALUES ('{status}', '{project}', 'Blocked', 'blocked', 1)",
                "INSERT INTO tasks (project_id, key, title, status_id, created_by, reporter_id, "
                f"blocked_reason) VALUES ('{project}', 'P-1', 'a', '{status}', '{pm}', '{pm}', "
                f"'Waiting'), ('{project}', 'P-2', 'b', '{status}', '{pm}', '{pm}', NULL)",
            )
        )
        upgrade(config, "0041")
        rows = asyncio.run(
            _run(test_db_url, "SELECT key, blocked_category FROM tasks ORDER BY key")
        )[0]
        try:
            asyncio.run(
                _run(test_db_url, "UPDATE tasks SET blocked_category = 'other' WHERE key = 'P-2'")
            )
            orphan = "accepted"
        except asyncpg.CheckViolationError:
            orphan = "rejected"
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, wipe))
    assert rows == [("P-1", "other"), ("P-2", None)]
    assert orphan == "rejected"


def test_attention_items_table_comes_and_goes_with_0042(test_db_url: str) -> None:
    """0042 (BE-04): the table exists at head, rejects a resolved item without a resolver,
    and is gone after a downgrade to 0041."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE attention_items, projects, users CASCADE"
    pm, project = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000b1"
    upgrade(config, "head")
    try:
        asyncio.run(
            _run(
                test_db_url,
                wipe,
                "INSERT INTO users (id, name, email, global_role) "
                f"VALUES ('{pm}', 'P', 'p@x', 'pm')",
                "INSERT INTO projects (id, code, name, created_by) "
                f"VALUES ('{project}', 'P', 'n', '{pm}')",
            )
        )
        try:
            asyncio.run(
                _run(
                    test_db_url,
                    "INSERT INTO attention_items (project_id, text, item_type, state, "
                    f"created_by, resolved_at) VALUES ('{project}', 'x', 'nudge', 'resolved', "
                    f"'{pm}', now())",
                )
            )
            half = "accepted"
        except asyncpg.CheckViolationError:
            half = "rejected"
        downgrade(config, "0041")
        gone = asyncio.run(_run(test_db_url, "SELECT to_regclass('attention_items') IS NULL"))[0]
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, wipe))
    assert half == "rejected"
    assert gone == [(True,)]


def test_existing_milestones_keep_their_state_with_0043(test_db_url: str) -> None:
    """0043: milestones already reached stay reached and count as marked by the PM; the flag
    cannot be set on an open milestone."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE milestones, projects, users CASCADE"
    pm, project = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000b1"
    downgrade(config, "0042")
    try:
        asyncio.run(
            _run(
                test_db_url,
                wipe,
                "INSERT INTO users (id, name, email, global_role) "
                f"VALUES ('{pm}', 'P', 'p@x', 'pm')",
                "INSERT INTO projects (id, code, name, created_by) "
                f"VALUES ('{project}', 'P', 'n', '{pm}')",
                "INSERT INTO milestones (project_id, code, name, due_date, created_by, "
                f"completed_at, completed_by) VALUES ('{project}', 'M-01', 'a', '2026-12-01', "
                f"'{pm}', now(), '{pm}'), ('{project}', 'M-02', 'b', '2026-12-31', '{pm}', "
                "NULL, NULL)",
            )
        )
        upgrade(config, "0043")
        rows = asyncio.run(
            _run(
                test_db_url,
                "SELECT code, completed_at IS NOT NULL, auto_completed FROM milestones "
                "ORDER BY code",
            )
        )[0]
        try:
            asyncio.run(
                _run(test_db_url, "UPDATE milestones SET auto_completed = true WHERE code = 'M-02'")
            )
            open_auto = "accepted"
        except asyncpg.CheckViolationError:
            open_auto = "rejected"
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, wipe))
    assert rows == [("M-01", True, False), ("M-02", False, False)]
    assert open_auto == "rejected"


def test_the_backfill_completes_milestones_whose_tasks_are_all_done(test_db_url: str) -> None:
    """0044: open milestones whose (not archived) linked tasks are all done are completed
    automatically, by the last task's assignee at its done time, audited; the rest is left
    alone; downgrading reopens exactly those."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE audit_events, tasks, milestones, project_statuses, projects, users CASCADE"
    pm, dev = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000a2"
    project = "00000000-0000-4000-8000-0000000000b1"
    done, todo = "00000000-0000-4000-8000-0000000000c1", "00000000-0000-4000-8000-0000000000c2"
    ms = {code: f"00000000-0000-4000-8000-0000000000d{n}" for n, code in enumerate("ABCDE", 1)}

    def task(n: int, milestone: str, status: str, finished: str | None, archived: bool) -> str:
        return (
            f"('{project}', 'P-{n}', 't', '{status}', '{pm}', '{pm}', '{dev}', '{ms[milestone]}', "
            f"{f"'{finished}'" if finished else 'NULL'}, {'now()' if archived else 'NULL'})"
        )

    downgrade(config, "0043")
    try:
        asyncio.run(
            _run(
                test_db_url,
                "ALTER TABLE audit_events DISABLE TRIGGER audit_events_append_only",
                wipe,
                "ALTER TABLE audit_events ENABLE TRIGGER audit_events_append_only",
                "INSERT INTO users (id, name, email, global_role) VALUES "
                f"('{pm}', 'P', 'p@x', 'pm'), ('{dev}', 'D', 'd@x', 'developer')",
                "INSERT INTO projects (id, code, name, created_by) "
                f"VALUES ('{project}', 'P', 'n', '{pm}')",
                "INSERT INTO project_statuses (id, project_id, name, category, position) VALUES "
                f"('{done}', '{project}', 'Done', 'done', 2), "
                f"('{todo}', '{project}', 'To do', 'todo', 1)",
                "INSERT INTO milestones (id, project_id, code, name, due_date, created_by, "
                "completed_at, completed_by) VALUES "
                + ", ".join(
                    f"('{ms[c]}', '{project}', 'M-{c}', '{c}', '2026-12-31', '{pm}', "
                    + ("now(), " + f"'{pm}')" if c == "D" else "NULL, NULL)")
                    for c in "ABCDE"
                ),
                "INSERT INTO tasks (project_id, key, title, status_id, created_by, reporter_id, "
                "assignee_id, milestone_id, completed_at, archived_at) VALUES "
                + ", ".join(
                    [
                        task(1, "A", done, "2026-12-01T09:00:00Z", False),
                        task(2, "A", done, "2026-12-05T09:00:00Z", False),
                        task(3, "B", done, "2026-12-01T09:00:00Z", False),
                        task(4, "B", todo, None, False),
                        task(5, "D", todo, None, False),
                        task(6, "E", done, "2026-12-02T09:00:00Z", False),
                        task(7, "E", todo, None, True),
                    ]
                ),
            )
        )
        upgrade(config, "0044")
        after = asyncio.run(
            _run(
                test_db_url,
                "SELECT code, completed_at IS NOT NULL, auto_completed, completed_by::text, "
                "completed_at = '2026-12-05T09:00:00Z' FROM milestones ORDER BY code",
                "SELECT count(*) FROM audit_events WHERE action = 'milestone.completed' "
                "AND after ->> 'backfill' = 'true'",
            )
        )
        downgrade(config, "0043")
        reopened = asyncio.run(
            _run(test_db_url, "SELECT code, completed_at IS NOT NULL FROM milestones ORDER BY code")
        )[0]
    finally:
        upgrade(config, "head")
        asyncio.run(
            _run(
                test_db_url,
                "ALTER TABLE audit_events DISABLE TRIGGER audit_events_append_only",
                wipe,
                "ALTER TABLE audit_events ENABLE TRIGGER audit_events_append_only",
            )
        )
    milestones, audited = after
    assert milestones == [
        ("M-A", True, True, dev, True),  # both tasks done: the later one's time and assignee
        ("M-B", False, False, None, None),  # one task still open
        ("M-C", False, False, None, None),  # no tasks
        ("M-D", True, False, pm, False),  # reached by the PM before: untouched
        ("M-E", True, True, dev, False),  # the open task is archived, so it does not count
    ]
    assert audited == [(2,)]
    assert reopened == [
        ("M-A", False),
        ("M-B", False),
        ("M-C", False),
        ("M-D", True),
        ("M-E", False),
    ]


def test_upgrading_0045_to_head_keeps_every_existing_row_and_rolling_back_too(
    test_db_url: str,
) -> None:
    """Production data preservation: 0046 and 0047 only add. Every row that exists at 0045 is
    identical afterwards (except the new `filters`, `from_client`, `ai` and review columns), the
    existing picklists are untouched, the new picklist values belong to the administrator, and a
    rollback to 0045 leaves the old rows as they were."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE project_reports, milestones, projects, picklist_values, users CASCADE"
    pm, admin = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000a2"
    project = "00000000-0000-4000-8000-0000000000b1"
    snapshot = [
        "SELECT row_to_json(x)::text FROM users x ORDER BY id",
        "SELECT row_to_json(x)::text FROM projects x ORDER BY id",
        "SELECT row_to_json(x)::text FROM milestones x ORDER BY id",
        "SELECT row_to_json(x)::text FROM picklist_values x "
        "WHERE list_key NOT LIKE 'pre_project_%' ORDER BY id",
        "SELECT (to_jsonb(x) - 'filters' - 'from_client' - 'ai' - 'reviewed_by' - 'reviewed_at')"
        "::text "
        "FROM project_reports x ORDER BY id",
    ]
    downgrade(config, "0045")
    try:
        asyncio.run(
            _run(
                test_db_url,
                wipe,
                "INSERT INTO users (id, name, email, global_role, created_at) VALUES "
                f"('{pm}', 'P', 'p@x', 'pm', '2020-01-01'), "
                f"('{admin}', 'A', 'a@x', 'admin', '2021-01-01')",
                "INSERT INTO projects (id, code, name, created_by) "
                f"VALUES ('{project}', 'P', 'n', '{pm}')",
                "INSERT INTO milestones (project_id, code, name, due_date, created_by) "
                f"VALUES ('{project}', 'M-01', 'a', '2026-12-01', '{pm}')",
                "INSERT INTO picklist_values (list_key, value, position, created_by) "
                f"VALUES ('project_category', 'Website', 1, '{pm}')",
                "INSERT INTO project_reports (project_id, kind, title, period_kind, content, "
                f"generated_at, prepared_by) VALUES ('{project}', 'tasks', 'T', 'overall', "
                f"'{{\"kpis\": []}}', now(), '{pm}')",
            )
        )
        before = asyncio.run(_run(test_db_url, *snapshot))
        upgrade(config, "head")
        after = asyncio.run(_run(test_db_url, *snapshot))
        new_values = asyncio.run(
            _run(
                test_db_url,
                "SELECT count(*), count(DISTINCT created_by), min(created_by::text) "
                "FROM picklist_values WHERE list_key LIKE 'pre_project_%'",
                "SELECT filters::text FROM project_reports",
            )
        )
        downgrade(config, "0045")
        rolled_back = asyncio.run(_run(test_db_url, *snapshot))
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, wipe))
    assert before == after == rolled_back
    assert new_values[0] == [(13, 1, admin)]  # seeded for the administrator, not the oldest user
    assert new_values[1] == [("{}",)]  # an old report was not narrowed


def test_0053_keeps_change_requests_and_can_be_rolled_back(test_db_url: str) -> None:
    """Every request that exists at 0052 is identical afterwards (no status, date or milestone
    changes). Rolling back puts requests waiting for the client into review again."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE change_requests, milestones, projects, users CASCADE"
    pm, project = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000b1"
    stone = "00000000-0000-4000-8000-0000000000c1"
    old = (
        "SELECT (to_jsonb(x) - 'sent_to_client_at' - 'assessed_due_date' "
        "- 'client_milestone_id' - 'client_requested_date')::text "
        "FROM change_requests x ORDER BY code"
    )
    dates = "SELECT due_date::text, original_due_date::text FROM milestones"
    downgrade(config, "0052")
    try:
        asyncio.run(
            _run(
                test_db_url,
                wipe,
                "INSERT INTO users (id, name, email, global_role) "
                f"VALUES ('{pm}', 'P', 'p@x', 'pm')",
                "INSERT INTO projects (id, code, name, created_by) "
                f"VALUES ('{project}', 'P', 'n', '{pm}')",
                "INSERT INTO milestones (id, project_id, code, name, due_date, original_due_date, "
                f"created_by) VALUES ('{stone}', '{project}', 'M-01', 'a', '2026-12-20', "
                f"'2026-12-01', '{pm}')",
                "INSERT INTO change_requests (project_id, code, title, description, status, "
                "milestone_id, requested_date, review_started_at, decided_at, submitted_by) "
                f"SELECT '{project}', c, 't', 'd', s, '{stone}', '2026-12-20'::date, r, d, "
                f"'{pm}'::uuid FROM (VALUES ('CR-01', 'pending', NULL::timestamptz, "
                "NULL::timestamptz), ('CR-02', 'in_review', now(), NULL), "
                "('CR-03', 'approved', now(), now()), ('CR-04', 'declined', now(), now())) "
                "AS v(c, s, r, d)",
            )
        )
        before = asyncio.run(_run(test_db_url, old, dates))
        upgrade(config, "head")
        after = asyncio.run(_run(test_db_url, old, dates))
        asyncio.run(
            _run(
                test_db_url,
                "UPDATE change_requests SET status = 'waiting_for_client', "
                "sent_to_client_at = now() WHERE code = 'CR-02'",
            )
        )
        downgrade(config, "0052")
        rolled_back = asyncio.run(
            _run(test_db_url, "SELECT code, status FROM change_requests ORDER BY code", dates)
        )
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, wipe))
    assert before == after
    assert rolled_back[0] == [
        ("CR-01", "pending"),
        ("CR-02", "in_review"),
        ("CR-03", "approved"),
        ("CR-04", "declined"),
    ]
    assert rolled_back[1] == before[1]


def test_0054_leaves_what_the_client_asked_for_empty_on_old_requests(test_db_url: str) -> None:
    """The date may have been replaced by an assessment already, so nothing is guessed."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE change_requests, milestones, projects, users CASCADE"
    pm, project = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000b1"
    stone = "00000000-0000-4000-8000-0000000000c1"
    kept = "SELECT milestone_id::text, requested_date::text, version FROM change_requests"
    downgrade(config, "0053")
    try:
        asyncio.run(
            _run(
                test_db_url,
                wipe,
                "INSERT INTO users (id, name, email, global_role) "
                f"VALUES ('{pm}', 'P', 'p@x', 'pm')",
                "INSERT INTO projects (id, code, name, created_by) "
                f"VALUES ('{project}', 'P', 'n', '{pm}')",
                "INSERT INTO milestones (id, project_id, code, name, due_date, created_by) "
                f"VALUES ('{stone}', '{project}', 'M-01', 'a', '2026-12-20', '{pm}')",
                "INSERT INTO change_requests (project_id, code, title, description, status, "
                "milestone_id, requested_date, review_started_at, submitted_by) VALUES "
                f"('{project}', 'CR-01', 't', 'd', 'in_review', '{stone}', '2027-01-20', now(), "
                f"'{pm}')",
            )
        )
        before = asyncio.run(_run(test_db_url, kept))
        upgrade(config, "head")
        after = asyncio.run(
            _run(
                test_db_url,
                kept,
                "SELECT client_milestone_id, client_requested_date FROM change_requests",
            )
        )
        downgrade(config, "0053")
        rolled_back = asyncio.run(_run(test_db_url, kept))
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, wipe))
    assert before[0] == after[0] == rolled_back[0]
    assert after[1] == [(None, None)]


def test_sql_migrations_are_applied_once_and_can_be_rolled_back(test_db_url: str) -> None:
    config = alembic_config(test_db_url)
    columns = """SELECT count(*) FROM information_schema.columns
                 WHERE table_name = 'project_offer_versions' AND column_name = 'sent_by'"""
    recorded = "SELECT version FROM supabase_migrations.schema_migrations"
    try:
        assert asyncio.run(sql_migrations.apply(test_db_url)) == []  # the fixture applied them
        applied = asyncio.run(_run(test_db_url, columns, recorded))
        downgrade(config, "0054")
        rolled_back = asyncio.run(_run(test_db_url, columns, recorded))
    finally:
        upgrade(config, "head")
    names = {p.name for p in sql_migrations.sql_folder("migrations").glob("*.sql")}
    assert applied[0] == [(1,)] and {str(r[0]) for r in applied[1]} == {n[:14] for n in names}
    assert rolled_back == [[(0,)], []]
    # Every migration comes with its rollback.
    assert names == {p.name for p in sql_migrations.sql_folder("rollbacks").glob("*.sql")}


def test_a_failing_sql_migration_leaves_nothing_behind(
    test_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "20990101000000_broken.sql").write_text(
        "begin;\ncreate table half_done (id int);\nselect 1 / 0;\ncommit;\n"
    )
    monkeypatch.setattr(sql_migrations, "sql_folder", lambda name: tmp_path)
    with pytest.raises(asyncpg.DivisionByZeroError):
        asyncio.run(sql_migrations.apply(test_db_url))
    left = asyncio.run(
        _run(
            test_db_url,
            "SELECT to_regclass('half_done') IS NULL",
            "SELECT 1 FROM supabase_migrations.schema_migrations WHERE version = '20990101000000'",
        )
    )
    assert left == [[(True,)], []]


def test_the_hosted_supabase_is_never_migrated(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_connection(url: object) -> None:
        raise AssertionError("connected")

    monkeypatch.setattr(sql_migrations, "connect", no_connection)
    for host in ("aws-0-eu-north-1.pooler.supabase.com", "db.abc.supabase.co"):
        assert asyncio.run(sql_migrations.apply(f"postgresql+asyncpg://u:p@{host}/postgres")) == []


def test_borek_reports_keep_reports_and_roll_the_new_types_back_to_other(test_db_url: str) -> None:
    """CR2: a report from before is untouched; a Steering summary becomes `other` on the way back,
    because the older version does not know the type."""
    config = alembic_config(test_db_url)
    wipe = "TRUNCATE project_reports, projects, users CASCADE"
    pm = "00000000-0000-4000-8000-0000000000a1"
    project = "00000000-0000-4000-8000-0000000000b1"
    insert = (
        "INSERT INTO project_reports (project_id, kind, title, period_kind, content, "
        f"generated_at, prepared_by) VALUES ('{project}', '%s', '%s', 'overall', "
        f"'{{\"kpis\": []}}', now(), '{pm}')"
    )
    reports = "SELECT title, kind, content::text FROM project_reports ORDER BY title"
    downgrade(config, "0054")
    try:
        asyncio.run(
            _run(
                test_db_url,
                wipe,
                "INSERT INTO users (id, name, email, global_role) "
                f"VALUES ('{pm}', 'P', 'p@x', 'pm')",
                "INSERT INTO projects (id, code, name, created_by) "
                f"VALUES ('{project}', 'P', 'n', '{pm}')",
                insert % ("project_status", "Old"),
            )
        )
        before = asyncio.run(_run(test_db_url, reports))
        upgrade(config, "head")
        after = asyncio.run(_run(test_db_url, reports))
        asyncio.run(_run(test_db_url, insert % ("steering", "Steering")))
        downgrade(config, "0054")
        rolled_back = asyncio.run(_run(test_db_url, reports))
    finally:
        upgrade(config, "head")
        asyncio.run(_run(test_db_url, wipe))
    assert before == after
    assert [r[:2] for r in rolled_back[0]] == [("Old", "project_status"), ("Steering", "other")]
