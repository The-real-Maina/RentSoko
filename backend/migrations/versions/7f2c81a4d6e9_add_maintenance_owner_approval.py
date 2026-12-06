"""add maintenance responsibility and owner approval

Revision ID: 7f2c81a4d6e9
Revises: e1b5b380fd9a
Create Date: 2026-12-07

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7f2c81a4d6e9"
down_revision: Union[str, Sequence[str], None] = "e1b5b380fd9a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


maintenance_responsibility = sa.Enum(
    "LANDLORD",
    "TENANT",
    "SHARED",
    "SERVICE_PROVIDER",
    "UNDETERMINED",
    name="maintenanceresponsibility",
    native_enum=False,
)
owner_approval_status = sa.Enum(
    "NOT_REQUIRED",
    "PENDING",
    "APPROVED",
    "DECLINED",
    name="ownerapprovalstatus",
    native_enum=False,
)


def upgrade() -> None:
    with op.batch_alter_table("tenant_requests") as batch_op:
        batch_op.add_column(
            sa.Column("maintenance_responsibility", maintenance_responsibility, nullable=True)
        )
        batch_op.add_column(sa.Column("estimated_cost", sa.Numeric(12, 2), nullable=True))
        batch_op.add_column(
            sa.Column(
                "owner_approval_status",
                owner_approval_status,
                nullable=False,
                server_default="NOT_REQUIRED",
            )
        )
        batch_op.alter_column("owner_approval_status", server_default=None)


def downgrade() -> None:
    with op.batch_alter_table("tenant_requests") as batch_op:
        batch_op.drop_column("owner_approval_status")
        batch_op.drop_column("estimated_cost")
        batch_op.drop_column("maintenance_responsibility")
