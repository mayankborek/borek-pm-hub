"""Pre-Projects (CR 1) and Project Offers with versions (CR 2)

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Start values of the three picklists; the administrator edits them afterwards. They are written
# only when a user exists to own them (picklist values need `created_by`); without rows the
# application falls back to the same lists (app.preprojects.options).
DEFAULTS = {
    "pre_project_type": ["Fixed price", "Time and material", "Retainer"],
    "pre_project_size": ["S", "M", "L", "XL"],
    "pre_project_status": ["New", "Qualified", "Offer in preparation", "Offer sent", "Won", "Lost"],
}


def _stamps() -> list[sa.Column[object]]:
    return [
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "pre_projects",
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("client_name", sa.String(length=200), nullable=False),
        sa.Column("client_organisation_id", sa.Uuid(), nullable=True),
        sa.Column("contact_name", sa.String(length=200), nullable=True),
        sa.Column("contact_position", sa.String(length=200), nullable=True),
        sa.Column("account_manager_id", sa.Uuid(), nullable=True),
        sa.Column("project_manager_id", sa.Uuid(), nullable=True),
        sa.Column("problem_statement", sa.Text(), nullable=True),
        sa.Column("project_type", sa.String(length=100), nullable=True),
        sa.Column("size_tier", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=100), nullable=False),
        sa.Column("decision_date", sa.Date(), nullable=True),
        sa.Column("second_meeting_date", sa.Date(), nullable=True),
        sa.Column("source_ref", sa.String(length=100), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pre_projects")),
        sa.UniqueConstraint("code", name=op.f("uq_pre_projects_code")),
        sa.UniqueConstraint("source_ref", name=op.f("uq_pre_projects_source_ref")),
        sa.UniqueConstraint("project_id", name=op.f("uq_pre_projects_project_id")),
        sa.ForeignKeyConstraint(
            ["client_organisation_id"],
            ["organisations.id"],
            name=op.f("fk_pre_projects_client_organisation_id_organisations"),
        ),
        sa.ForeignKeyConstraint(
            ["account_manager_id"],
            ["users.id"],
            name=op.f("fk_pre_projects_account_manager_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["project_manager_id"],
            ["users.id"],
            name=op.f("fk_pre_projects_project_manager_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_pre_projects_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_pre_projects_created_by_users")
        ),
    )
    op.create_index("ix_pre_projects_project_manager_id", "pre_projects", ["project_manager_id"])
    op.create_index("ix_pre_projects_account_manager_id", "pre_projects", ["account_manager_id"])

    op.create_table(
        "project_offers",
        sa.Column("pre_project_id", sa.Uuid(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("current_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_offers")),
        sa.UniqueConstraint("pre_project_id", name=op.f("uq_project_offers_pre_project_id")),
        sa.UniqueConstraint("project_id", name=op.f("uq_project_offers_project_id")),
        sa.CheckConstraint(
            "status IN ('draft', 'sent', 'accepted', 'declined')",
            name=op.f("ck_project_offers_status"),
        ),
        sa.CheckConstraint(
            "pre_project_id IS NOT NULL OR project_id IS NOT NULL",
            name=op.f("ck_project_offers_belongs_somewhere"),
        ),
        sa.ForeignKeyConstraint(
            ["pre_project_id"],
            ["pre_projects.id"],
            name=op.f("fk_project_offers_pre_project_id_pre_projects"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_project_offers_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_project_offers_created_by_users")
        ),
    )

    op.create_table(
        "project_offer_versions",
        sa.Column("offer_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("form", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("file_name", sa.String(length=255), nullable=True),
        sa.Column("storage_key", sa.String(length=64), nullable=True),
        sa.Column("content_type", sa.String(length=100), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("extraction", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_offer_versions")),
        sa.UniqueConstraint(
            "offer_id", "number", name=op.f("uq_project_offer_versions_offer_id_number")
        ),
        sa.CheckConstraint(
            "source IN ('created', 'uploaded')", name=op.f("ck_project_offer_versions_source")
        ),
        sa.ForeignKeyConstraint(
            ["offer_id"],
            ["project_offers.id"],
            name=op.f("fk_project_offer_versions_offer_id_project_offers"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_project_offer_versions_created_by_users")
        ),
    )

    # Role matrix rows are code, not data. Picklist start values need an owner.
    bind = op.get_bind()
    owner = bind.execute(
        sa.text(
            "SELECT id FROM users "
            "ORDER BY (global_role = 'admin' AND is_active) DESC, created_at LIMIT 1"
        )
    ).scalar()
    if owner is not None:
        for key, values in DEFAULTS.items():
            for position, value in enumerate(values, start=1):
                bind.execute(
                    sa.text(
                        "INSERT INTO picklist_values (list_key, value, position, created_by) "
                        "VALUES (:k, :v, :p, :u) ON CONFLICT DO NOTHING"
                    ),
                    {"k": key, "v": value, "p": position, "u": owner},
                )


def downgrade() -> None:
    op.execute(
        "DELETE FROM picklist_values WHERE list_key IN "
        "('pre_project_type', 'pre_project_size', 'pre_project_status')"
    )
    op.drop_table("project_offer_versions")
    op.drop_table("project_offers")
    op.drop_index("ix_pre_projects_account_manager_id", table_name="pre_projects")
    op.drop_index("ix_pre_projects_project_manager_id", table_name="pre_projects")
    op.drop_table("pre_projects")
