"""Data Management Center: the documents and the one conversation of a client project.

`uploader_role` and `sender_role` keep the person's role at that moment: only the uploader's role
may remove a document, and the lists still show the right role after someone changes roles.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.common.enums import DataCenterRole, sql_in
from app.core.database import Base, IdMixin


class ProjectDocument(IdMixin, Base):
    """A file shared on a client project. Removing it archives it; the stored file is kept."""

    __tablename__ = "project_documents"
    __table_args__ = (
        UniqueConstraint("id", "project_id"),  # target of the attachments' foreign key
        CheckConstraint(sql_in("uploader_role", DataCenterRole), name="uploader_role"),
        Index("ix_project_documents_project_id_created_at", "project_id", "created_at"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(64), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    uploader_role: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectMessage(IdMixin, Base):
    """A message in the project's conversation. Never changed after it is sent."""

    __tablename__ = "project_messages"
    __table_args__ = (
        UniqueConstraint("id", "project_id"),  # target of the attachments' foreign key
        CheckConstraint(sql_in("sender_role", DataCenterRole), name="sender_role"),
        Index("ix_project_messages_project_id_created_at", "project_id", "created_at"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), nullable=False)
    sender_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    sender_role: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ProjectMessageAttachment(Base):
    """A project document attached to a message. Only the link: the file and its details stay on
    the document, so an attached file is always in the document list too. Both foreign keys carry
    `project_id`, so the database refuses a document of another project."""

    __tablename__ = "project_message_attachments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["message_id", "project_id"],
            ["project_messages.id", "project_messages.project_id"],
            name="fk_project_message_attachments_message_id_project_messages",
        ),
        ForeignKeyConstraint(
            ["document_id", "project_id"],
            ["project_documents.id", "project_documents.project_id"],
            name="fk_project_message_attachments_document_id_project_documents",
        ),
        Index("ix_project_message_attachments_document_id", "document_id"),
    )

    message_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
