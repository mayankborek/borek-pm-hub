"""Portfolio health: the status board of a project (BE-02), shown on the Portfolio overview tab.

One row per project, written only by the project's lead PM: how happy the client is (with a
short reason) and whether something blocks the project (with a note). No row yet means nothing
was ever saved: the API shows "unknown" / "no blockers" and the board counts as stale.
"""

import uuid
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin

MAX_CLIENT_REASON = 200
MAX_BLOCKER_NOTE = 1_000


class ClientStatus(StrEnum):
    HAPPY = "happy"
    NEUTRAL = "neutral"
    AT_RISK = "at_risk"
    UNKNOWN = "unknown"


class BlockerStatus(StrEnum):
    NO_BLOCKERS = "no_blockers"
    TO_DISCUSS = "to_discuss"
    BLOCKER = "blocker"
    RESOLVED = "resolved"


def _in(column: str, values: type[StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(v.value) for v in values)})"


class ProjectStatusBoard(TimestampMixin, Base):
    __tablename__ = "project_status_board"
    __table_args__ = (
        CheckConstraint(_in("client_status", ClientStatus), name="client_status_valid"),
        CheckConstraint(_in("blocker_status", BlockerStatus), name="blocker_status_valid"),
        CheckConstraint(
            f"char_length(client_reason) <= {MAX_CLIENT_REASON}", name="client_reason_length"
        ),
        CheckConstraint(
            f"char_length(blocker_note) <= {MAX_BLOCKER_NOTE}", name="blocker_note_length"
        ),
    )

    # One row per project: the project id is the key.
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), primary_key=True)
    client_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ClientStatus.UNKNOWN.value,
        server_default=ClientStatus.UNKNOWN.value,
    )
    client_reason: Mapped[str | None] = mapped_column(Text)
    blocker_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=BlockerStatus.NO_BLOCKERS.value,
        server_default=BlockerStatus.NO_BLOCKERS.value,
    )
    blocker_note: Mapped[str | None] = mapped_column(Text)
    # Who saved last; `updated_at` (TimestampMixin) is when. Stale = not saved for 14+ days.
    updated_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )

    __mapper_args__ = {"version_id_col": version}
