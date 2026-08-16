"""admin tables (audit_logs, user_preferences)

Revision ID: 0005
Revises: 0004
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(64), server_default=""),
        sa.Column("resource_id", sa.String(36), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_logs_tenant_time", "audit_logs", ["tenant_id", "created_at"])
    op.create_table(
        "user_preferences",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("wake_word", sa.String(32), server_default="贾维斯"),
        sa.Column("language", sa.String(16), server_default="zh-CN"),
        sa.Column("tone", sa.String(16), server_default="neutral"),
        sa.Column("theme", sa.String(16), server_default="neon"),
        sa.Column("data", sa.JSON(), server_default="{}"),
    )


def downgrade() -> None:
    op.drop_table("user_preferences")
    op.drop_table("audit_logs")
