"""add tenant portal workflows

Revision ID: e1b5b380fd9a
Revises: 9c4a24f7d8a1
Create Date: 2026-12-07

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e1b5b380fd9a"
down_revision: Union[str, Sequence[str], None] = "9c4a24f7d8a1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


request_type = sa.Enum(
    "MAINTENANCE",
    "RENEWAL",
    "MOVE_OUT",
    name="tenantrequesttype",
    native_enum=False,
)
request_status = sa.Enum(
    "SUBMITTED",
    "IN_PROGRESS",
    "RESOLVED",
    "ACCEPTED",
    "DECLINED",
    "CLOSED",
    name="tenantrequeststatus",
    native_enum=False,
)


def upgrade() -> None:
    with op.batch_alter_table("leases") as batch_op:
        batch_op.add_column(
            sa.Column("rent_due_day", sa.Integer(), nullable=False, server_default="1")
        )
        batch_op.alter_column("rent_due_day", server_default=None)

    op.create_table(
        "tenant_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("lease_id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("request_type", request_type, nullable=False),
        sa.Column("subject", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", request_status, nullable=False),
        sa.Column("assigned_agency_id", sa.String(length=36), nullable=True),
        sa.Column("assigned_landlord_id", sa.String(length=36), nullable=True),
        sa.Column("response", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["assigned_agency_id"], ["agencies.id"]),
        sa.ForeignKeyConstraint(["assigned_landlord_id"], ["landlords.id"]),
        sa.ForeignKeyConstraint(["lease_id"], ["leases.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tenant_requests_lease_id", "tenant_requests", ["lease_id"])
    op.create_index("ix_tenant_requests_tenant_id", "tenant_requests", ["tenant_id"])
    op.create_index("ix_tenant_requests_request_type", "tenant_requests", ["request_type"])
    op.create_index("ix_tenant_requests_status", "tenant_requests", ["status"])
    op.create_index(
        "ix_tenant_requests_assigned_agency_id", "tenant_requests", ["assigned_agency_id"]
    )
    op.create_index(
        "ix_tenant_requests_assigned_landlord_id", "tenant_requests", ["assigned_landlord_id"]
    )

    op.create_table(
        "tenant_notices",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("lease_id", sa.String(length=36), nullable=False),
        sa.Column("created_by_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["lease_id"], ["leases.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tenant_notices_lease_id", "tenant_notices", ["lease_id"])
    op.create_index("ix_tenant_notices_created_by_id", "tenant_notices", ["created_by_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("resource_type", sa.String(length=40), nullable=False),
        sa.Column("resource_id", sa.String(length=36), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_table("notifications")

    op.drop_index("ix_tenant_notices_created_by_id", table_name="tenant_notices")
    op.drop_index("ix_tenant_notices_lease_id", table_name="tenant_notices")
    op.drop_table("tenant_notices")

    op.drop_index("ix_tenant_requests_assigned_landlord_id", table_name="tenant_requests")
    op.drop_index("ix_tenant_requests_assigned_agency_id", table_name="tenant_requests")
    op.drop_index("ix_tenant_requests_status", table_name="tenant_requests")
    op.drop_index("ix_tenant_requests_request_type", table_name="tenant_requests")
    op.drop_index("ix_tenant_requests_tenant_id", table_name="tenant_requests")
    op.drop_index("ix_tenant_requests_lease_id", table_name="tenant_requests")
    op.drop_table("tenant_requests")

    with op.batch_alter_table("leases") as batch_op:
        batch_op.drop_column("rent_due_day")
