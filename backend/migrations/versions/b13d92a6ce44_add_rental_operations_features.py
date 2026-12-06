"""add work orders, inspections, reminders and activity logs

Revision ID: b13d92a6ce44
Revises: 7f2c81a4d6e9
Create Date: 2026-12-08

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b13d92a6ce44"
down_revision: Union[str, Sequence[str], None] = "7f2c81a4d6e9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    request_columns = {column["name"] for column in inspector.get_columns("tenant_requests")}
    work_order_columns = [
        sa.Column("contractor_name", sa.String(160), nullable=True),
        sa.Column("contractor_phone", sa.String(32), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_cost", sa.Numeric(12, 2), nullable=True),
        sa.Column("completion_notes", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    ]
    missing_request_columns = [
        column for column in work_order_columns if column.name not in request_columns
    ]
    if missing_request_columns:
        with op.batch_alter_table("tenant_requests") as batch_op:
            for column in missing_request_columns:
                batch_op.add_column(column)

    inspector = sa.inspect(bind)
    notification_columns = {
        column["name"] for column in inspector.get_columns("notifications")
    }
    notification_constraints = inspector.get_unique_constraints("notifications")
    has_dedupe_constraint = any(
        constraint.get("name") == "uq_notifications_dedupe_key"
        for constraint in notification_constraints
    )
    if "dedupe_key" not in notification_columns or not has_dedupe_constraint:
        with op.batch_alter_table("notifications") as batch_op:
            if "dedupe_key" not in notification_columns:
                batch_op.add_column(sa.Column("dedupe_key", sa.String(200), nullable=True))
            if not has_dedupe_constraint:
                batch_op.create_unique_constraint(
                    "uq_notifications_dedupe_key", ["dedupe_key"]
                )

    existing_tables = set(inspector.get_table_names())
    if "inspections" not in existing_tables:
        op.create_table(
            "inspections",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("lease_id", sa.String(36), sa.ForeignKey("leases.id"), nullable=False),
            sa.Column("created_by_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("inspection_type", sa.String(20), nullable=False),
            sa.Column("inspection_date", sa.Date(), nullable=False),
            sa.Column("kitchen_condition", sa.String(24), nullable=False),
            sa.Column("bathroom_condition", sa.String(24), nullable=False),
            sa.Column("living_area_condition", sa.String(24), nullable=False),
            sa.Column("bedroom_condition", sa.String(24), nullable=False),
            sa.Column("plumbing_condition", sa.String(24), nullable=False),
            sa.Column("electrical_condition", sa.String(24), nullable=False),
            sa.Column("doors_windows_condition", sa.String(24), nullable=False),
            sa.Column("common_areas_condition", sa.String(24), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    inspector = sa.inspect(bind)
    inspection_indexes = {index["name"] for index in inspector.get_indexes("inspections")}
    if "ix_inspections_lease_id" not in inspection_indexes:
        op.create_index("ix_inspections_lease_id", "inspections", ["lease_id"])
    if "ix_inspections_created_by_id" not in inspection_indexes:
        op.create_index("ix_inspections_created_by_id", "inspections", ["created_by_id"])

    if "activity_logs" not in existing_tables:
        op.create_table(
            "activity_logs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("actor_email", sa.String(254), nullable=False),
            sa.Column("actor_role", sa.String(20), nullable=False),
            sa.Column("action", sa.String(40), nullable=False),
            sa.Column("resource_type", sa.String(40), nullable=False),
            sa.Column("resource_id", sa.String(36), nullable=True),
            sa.Column("summary", sa.String(300), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    inspector = sa.inspect(bind)
    activity_indexes = {index["name"] for index in inspector.get_indexes("activity_logs")}
    if "ix_activity_logs_created_at" not in activity_indexes:
        op.create_index("ix_activity_logs_created_at", "activity_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_activity_logs_created_at", table_name="activity_logs")
    op.drop_table("activity_logs")
    op.drop_index("ix_inspections_created_by_id", table_name="inspections")
    op.drop_index("ix_inspections_lease_id", table_name="inspections")
    op.drop_table("inspections")

    with op.batch_alter_table("notifications") as batch_op:
        batch_op.drop_constraint("uq_notifications_dedupe_key", type_="unique")
        batch_op.drop_column("dedupe_key")

    with op.batch_alter_table("tenant_requests") as batch_op:
        batch_op.drop_column("resolved_at")
        batch_op.drop_column("completion_notes")
        batch_op.drop_column("actual_cost")
        batch_op.drop_column("scheduled_at")
        batch_op.drop_column("contractor_phone")
        batch_op.drop_column("contractor_name")
