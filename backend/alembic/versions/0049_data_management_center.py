"""Data Management Center: documents and messages of client projects

Adds three tables; nothing existing is changed.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = "('client', 'pm', 'account_manager', 'manager')"


def upgrade() -> None:
    op.create_table(
        "project_documents",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=64), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("uploader_role", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            f"uploader_role IN {ROLES}", name=op.f("ck_project_documents_uploader_role")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_project_documents_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"], ["users.id"], name=op.f("fk_project_documents_uploaded_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_documents")),
        sa.UniqueConstraint("id", "project_id", name=op.f("uq_project_documents_id_project_id")),
    )
    op.create_index(
        "ix_project_documents_project_id_created_at",
        "project_documents",
        ["project_id", "created_at"],
    )
    op.create_table(
        "project_messages",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("sender_id", sa.Uuid(), nullable=False),
        sa.Column("sender_role", sa.String(length=20), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(f"sender_role IN {ROLES}", name=op.f("ck_project_messages_sender_role")),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_project_messages_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["sender_id"], ["users.id"], name=op.f("fk_project_messages_sender_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_messages")),
        sa.UniqueConstraint("id", "project_id", name=op.f("uq_project_messages_id_project_id")),
    )
    op.create_index(
        "ix_project_messages_project_id_created_at",
        "project_messages",
        ["project_id", "created_at"],
    )
    op.create_table(
        "project_message_attachments",
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["message_id", "project_id"],
            ["project_messages.id", "project_messages.project_id"],
            name="fk_project_message_attachments_message_id_project_messages",
        ),
        sa.ForeignKeyConstraint(
            ["document_id", "project_id"],
            ["project_documents.id", "project_documents.project_id"],
            name="fk_project_message_attachments_document_id_project_documents",
        ),
        sa.PrimaryKeyConstraint(
            "message_id", "document_id", name=op.f("pk_project_message_attachments")
        ),
    )
    op.create_index(
        "ix_project_message_attachments_document_id",
        "project_message_attachments",
        ["document_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_project_message_attachments_document_id", table_name="project_message_attachments"
    )
    op.drop_table("project_message_attachments")
    op.drop_index("ix_project_messages_project_id_created_at", table_name="project_messages")
    op.drop_table("project_messages")
    op.drop_index("ix_project_documents_project_id_created_at", table_name="project_documents")
    op.drop_table("project_documents")
