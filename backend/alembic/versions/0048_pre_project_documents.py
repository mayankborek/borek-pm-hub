"""Documents kept on a Pre-Project (BF-AT-06)

Adds one table; nothing existing is changed.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pre_project_documents",
        sa.Column("pre_project_id", sa.Uuid(), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=64), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pre_project_documents")),
        sa.ForeignKeyConstraint(
            ["pre_project_id"],
            ["pre_projects.id"],
            name=op.f("fk_pre_project_documents_pre_project_id_pre_projects"),
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"],
            ["users.id"],
            name=op.f("fk_pre_project_documents_uploaded_by_users"),
        ),
    )
    op.create_index(
        "ix_pre_project_documents_pre_project_id", "pre_project_documents", ["pre_project_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_pre_project_documents_pre_project_id", table_name="pre_project_documents")
    op.drop_table("pre_project_documents")
