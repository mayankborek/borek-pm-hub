"""Management attention items (BE-04): what a project's lead PM needs from management.

Each item is a short text with a type (a decision to take, a nudge to give, a client answer to
chase) and a state: open -> communicated (raised with management) -> resolved. At most five
open or communicated items per project. Resolved items stay on the overview for 14 days, then
only in the history. Nothing is deleted: removing an item archives it.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin

MAX_TEXT = 500
MAX_OPEN = 5  # open + communicated per project
RESOLVED_VISIBLE_DAYS = 14


class AttentionType(StrEnum):
    DECISION = "decision"
    NUDGE = "nudge"
    CLIENT_ANSWER = "client_answer"


class AttentionState(StrEnum):
    OPEN = "open"
    COMMUNICATED = "communicated"
    RESOLVED = "resolved"


def _in(column: str, values: type[StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(v.value) for v in values)})"


class AttentionItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "attention_items"
    __table_args__ = (
        CheckConstraint(_in("item_type", AttentionType), name="item_type_valid"),
        CheckConstraint(_in("state", AttentionState), name="state_valid"),
        CheckConstraint(f"char_length(text) BETWEEN 1 AND {MAX_TEXT}", name="text_length"),
        # Resolved <=> who and when are known.
        CheckConstraint(
            "(state = 'resolved') = (resolved_at IS NOT NULL)", name="resolved_at_with_state"
        ),
        CheckConstraint("(resolved_at IS NULL) = (resolved_by IS NULL)", name="resolved_pair"),
        Index("ix_attention_items_project_id_state", "project_id", "state"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    item_type: Mapped[str] = mapped_column(String(20), nullable=False)
    state: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=AttentionState.OPEN.value,
        server_default=AttentionState.OPEN.value,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=sql_text("1")
    )

    __mapper_args__ = {"version_id_col": version}
