"""wallet-mcp execution_legs

Revision ID: b5e8d2f4a9c1
Revises: 7d92b3c1f8a5
Create Date: 2026-11-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "b5e8d2f4a9c1"
down_revision: Union[str, Sequence[str], None] = "7d92b3c1f8a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "execution_legs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("proposal_id", sa.Integer(),
                  sa.ForeignKey("rebalance_proposals.id"), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=True),
        sa.Column("book", sa.String(length=16), nullable=False),
        sa.Column("side", sa.String(length=8), nullable=False),
        sa.Column("from_token", sa.String(length=64), nullable=False),
        sa.Column("to_token", sa.String(length=64), nullable=False),
        sa.Column("from_amount_base_units", sa.BigInteger(), nullable=False),
        sa.Column("notional_usd_estimate", sa.Numeric(20, 2), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("tx_hash", sa.String(length=80), nullable=True),
        sa.Column("raw_response", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_execution_legs_proposal_id", "execution_legs", ["proposal_id"])


def downgrade() -> None:
    op.drop_index("ix_execution_legs_proposal_id", table_name="execution_legs")
    op.drop_table("execution_legs")
