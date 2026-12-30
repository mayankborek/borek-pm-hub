"""Pre-Projects (CR 1): qualified leads from Borek Pitch, before there is a delivery project, and
the Project Offer kept on them (CR 2).

The Pre-Project data model and API from Pitch are not part of this change: these tables hold what
the Pre-Projects tab needs, and `source_ref` is where a Pitch id will go once the integration is
built. A Project Offer belongs to a Pre-Project, and once the project is created also to that
delivery project (`project_id`); a project that never had a Pre-Project has an offer of its own.
"""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.common.enums import sql_in
from app.core.database import Base, IdMixin, TimestampMixin


class OfferStatus(StrEnum):
    """Where the offer is in its workflow. Not the status of the Pre-Project (`PreProject.status`),
    which is a value of the administrator's picklist."""

    READING = "reading"  # uploaded, AI is reading it
    FAILED = "failed"  # it could not be read
    DRAFT = "draft"  # read: checked and edited until it is sent
    LOCKED = "locked"  # saved with the form: nobody changes it any more; not with the PM yet
    SENT = "sent"  # with the Project Manager
    ACCEPTED = "accepted"  # the project was created from it
    # Saved before offers held the project name, code and team (migration 0049): the only state in
    # which a version is added to an existing offer, because no project could be made from it.
    INCOMPLETE = "incomplete"


# The PM sees an offer only once it was sent to them; every other status is hidden from them.
SENT_TO_PM = frozenset({OfferStatus.SENT, OfferStatus.ACCEPTED})
# Their content may still have gaps: it is an `OfferDraft`, not an `OfferForm`.
UNFINISHED = frozenset({OfferStatus.READING, OfferStatus.FAILED, OfferStatus.DRAFT})


class OfferSource(StrEnum):
    CREATED = "created"  # the form
    UPLOADED = "uploaded"  # a PDF or Word file


class PreProject(IdMixin, TimestampMixin, Base):
    __tablename__ = "pre_projects"
    __table_args__ = (
        Index("ix_pre_projects_project_manager_id", "project_manager_id"),
        Index("ix_pre_projects_account_manager_id", "account_manager_id"),
    )

    code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)  # PP-0001
    client_name: Mapped[str] = mapped_column(String(200), nullable=False)
    client_organisation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("organisations.id")
    )
    contact_name: Mapped[str | None] = mapped_column(String(200))
    contact_position: Mapped[str | None] = mapped_column(String(200))
    account_manager_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    project_manager_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    problem_statement: Mapped[str | None] = mapped_column(Text)
    # The three below are values of the picklists the administrator edits.
    project_type: Mapped[str | None] = mapped_column(String(100))
    size_tier: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(100), nullable=False)
    decision_date: Mapped[date | None] = mapped_column(Date)  # the client's target decision
    second_meeting_date: Mapped[date | None] = mapped_column(Date)
    source_ref: Mapped[str | None] = mapped_column(String(100), unique=True)  # Pitch id
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("projects.id"), unique=True
    )  # the delivery project made from its offer
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )

    __mapper_args__ = {"version_id_col": version}


class ProjectOffer(IdMixin, TimestampMixin, Base):
    __tablename__ = "project_offers"
    __table_args__ = (
        CheckConstraint(sql_in("status", OfferStatus), name="status"),
        CheckConstraint(
            "pre_project_id IS NOT NULL OR project_id IS NOT NULL", name="belongs_somewhere"
        ),
    )

    pre_project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pre_projects.id"), unique=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("projects.id"), unique=True
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    current_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )

    __mapper_args__ = {"version_id_col": version}


class ProjectOfferVersion(IdMixin, Base):
    """One save of the offer: the form as written, or an uploaded file. Never changed after it was
    sent or locked; until then the `form` of a draft holds the edits."""

    __tablename__ = "project_offer_versions"
    __table_args__ = (
        UniqueConstraint("offer_id", "number"),
        CheckConstraint(sql_in("source", OfferSource), name="source"),
        CheckConstraint("(sent_by IS NULL) = (sent_at IS NULL)", name="sent_pair"),
        CheckConstraint("(edited_by IS NULL) = (edited_at IS NULL)", name="edited_pair"),
    )

    offer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("project_offers.id"), nullable=False
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    # What the project is made from: `OfferForm`, or `OfferDraft` while the offer is unfinished.
    form: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    file_name: Mapped[str | None] = mapped_column(String(255))
    storage_key: Mapped[str | None] = mapped_column(String(64))
    content_type: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    # What was read from the uploaded file, never edited: `OfferExtraction` reads every row.
    extraction: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Who sent the offer to the PM, and who last edited it before that.
    sent_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    edited_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PreProjectDocument(IdMixin, Base):
    """A file kept on a Pre-Project (briefs, notes, decks). Separate from the Project Offer and its
    versions; never changed after the upload."""

    __tablename__ = "pre_project_documents"
    __table_args__ = (Index("ix_pre_project_documents_pre_project_id", "pre_project_id"),)

    pre_project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("pre_projects.id"), nullable=False
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(64), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
