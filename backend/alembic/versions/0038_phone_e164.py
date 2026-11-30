"""phone numbers: convert valid ones to E.164, clear the ones that are not real numbers (BE-04)

Applies to users.phone (profiles, client contacts) and stakeholders.phone. From now on the API
only accepts numbers with + and the country code that are valid for their country, and stores
them as E.164 (`+4915123456789`).

Existing values (Mayank, 27.11.2026): a valid one is rewritten in E.164; one that does not pass
(no + and country code, wrong length for the country, letters...) is **cleared**. Only the phone
is emptied, the person or stakeholder stays. Every cleared value is written to the audit log
(`user.phone_cleared` / `stakeholder.phone_cleared`, old value in `before`), so it can be looked
up; the count per table goes to the migration log.

The rule is copied here on purpose (not imported from app code), so this migration keeps doing
the same thing when the app's rule changes later.

Revision ID: 0038
Revises: 0037
Create Date: 2026-11-30
"""

import json
import logging
import re
from collections.abc import Sequence

import phonenumbers
import sqlalchemy as sa

from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

_CHARS = re.compile(r"^[0-9+()\-./ ]{3,50}$")
# table -> (audit entity type, column holding the project, if any)
_TABLES = {"users": ("user", None), "stakeholders": ("stakeholder", "project_id")}


def to_e164(value: str) -> str | None:
    """The E.164 form of a valid number, or None when it does not pass the new rule."""
    value = value.strip()
    if not value or not _CHARS.fullmatch(value) or not value.startswith("+"):
        return None
    try:
        number = phonenumbers.parse(value, None)
    except phonenumbers.NumberParseException:
        return None
    if number.extension or not phonenumbers.is_valid_number(number):
        return None
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def normalise_phones(conn: sa.Connection) -> dict[str, tuple[int, int]]:
    """Rewrite or clear every stored phone. Returns {table: (converted, cleared)}."""
    result: dict[str, tuple[int, int]] = {}
    for table, (entity_type, project_column) in _TABLES.items():
        project = project_column or "NULL::uuid"
        rows = conn.execute(
            sa.text(f"SELECT id, phone, {project} FROM {table} WHERE phone IS NOT NULL")
        ).all()
        converted = cleared = 0
        for row_id, phone, project_id in rows:
            new = to_e164(phone)
            if new == phone:
                continue
            conn.execute(
                sa.text(f"UPDATE {table} SET phone = :phone WHERE id = :id"),
                {"phone": new, "id": row_id},
            )
            if new is not None:
                converted += 1
                continue
            cleared += 1
            conn.execute(
                sa.text(
                    "INSERT INTO audit_events "
                    "(action, entity_type, entity_id, project_id, before, after) "
                    "VALUES (:action, :entity_type, :entity_id, :project_id, "
                    "CAST(:before AS jsonb), CAST(:after AS jsonb))"
                ),
                {
                    "action": f"{entity_type}.phone_cleared",
                    "entity_type": entity_type,
                    "entity_id": row_id,
                    "project_id": project_id,
                    "before": json.dumps({"phone": phone}),
                    "after": json.dumps({"phone": None, "reason": "not a valid number (0038)"}),
                },
            )
        result[table] = (converted, cleared)
        log.info("0038 %s.phone: %d converted to E.164, %d cleared", table, converted, cleared)
    return result


def upgrade() -> None:
    normalise_phones(op.get_bind())


def downgrade() -> None:
    # Nothing to undo in the schema. Converted numbers stay in E.164 (still readable), and the
    # cleared ones are in the audit log (`*.phone_cleared`, `before`).
    pass
