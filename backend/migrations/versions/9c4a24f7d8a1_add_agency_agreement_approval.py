"""add agency agreement approval workflow

Revision ID: 9c4a24f7d8a1
Revises: 442d7283eea6
Create Date: 2026-12-06

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9c4a24f7d8a1"
down_revision: Union[str, Sequence[str], None] = "442d7283eea6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


agreement_status = sa.Enum(
    "PENDING_AGENCY",
    "PENDING_LANDLORD",
    "ACTIVE",
    "DECLINED",
    name="agreementstatus",
    native_enum=False,
)


def upgrade() -> None:
    with op.batch_alter_table("management_agreements") as batch_op:
        batch_op.alter_column(
            "commission_rate",
            existing_type=sa.Numeric(precision=5, scale=2),
            nullable=True,
        )
        batch_op.add_column(
            sa.Column(
                "status",
                agreement_status,
                nullable=False,
                server_default="ACTIVE",
            )
        )
        batch_op.alter_column("status", server_default=None)


def downgrade() -> None:
    op.execute(
        "UPDATE management_agreements SET commission_rate = 0 "
        "WHERE commission_rate IS NULL"
    )
    with op.batch_alter_table("management_agreements") as batch_op:
        batch_op.alter_column(
            "commission_rate",
            existing_type=sa.Numeric(precision=5, scale=2),
            nullable=False,
        )
        batch_op.drop_column("status")
