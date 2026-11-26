"""drop execution_legs — wallet execution moved to the user's own Wallet MCP

Revision ID: a1b2c3d4e5f6
Revises: b5e8d2f4a9c1
Create Date: 2026-11-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "b5e8d2f4a9c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_table("execution_legs")


def downgrade() -> None:
    op.create_table(
        "execution_legs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("proposal_id", sa.Integer(),
                  sa.ForeignKey("rebalance_proposals.id"), index=True),
        sa.Column("symbol", sa.String(32), nullable=True),
        sa.Column("book", sa.String(16), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("from_token", sa.String(64), nullable=False),
        sa.Column("to_token", sa.String(64), nullable=False),
        sa.Column("from_amount_base_units", sa.BigInteger(), nullable=False),
        sa.Column("notional_usd_estimate", sa.Numeric(20, 2)),
        sa.Column("status", sa.String(16), nullable=False,
                  server_default="pending"),
        sa.Column("tx_hash", sa.String(80), nullable=True),
        sa.Column("raw_response", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )
