"""Idempotent DDL for tables that already exist in a deployed database.

`Base.metadata.create_all` creates missing tables but never adds columns or
changes constraints, so the multi-user columns are patched explicitly here and
run at startup. Every statement is safe to repeat.
"""

import logging

from sqlalchemy import text

from .db import engine

log = logging.getLogger(__name__)

_STATEMENTS = [
    # owner_id: >0 = a personal key / wallet book; 0 is a pre-tenancy row
    "ALTER TABLE holdings ADD COLUMN IF NOT EXISTS owner_id INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE rebalance_proposals ADD COLUMN IF NOT EXISTS owner_id INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE wallet_accounts ADD COLUMN IF NOT EXISTS owner_id INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS owner_id INTEGER NOT NULL DEFAULT 0",
    "CREATE INDEX IF NOT EXISTS ix_holdings_owner_id ON holdings (owner_id)",
    "CREATE INDEX IF NOT EXISTS ix_rebalance_proposals_owner_id ON rebalance_proposals (owner_id)",
    "CREATE INDEX IF NOT EXISTS ix_wallet_accounts_owner_id ON wallet_accounts (owner_id)",
    "CREATE INDEX IF NOT EXISTS ix_audit_log_owner_id ON audit_log (owner_id)",
    # A wallet address is unique per owner, not globally: two people may track
    # the same public address from their own books.
    "ALTER TABLE wallet_accounts DROP CONSTRAINT IF EXISTS wallet_accounts_address_key",
    "DROP INDEX IF EXISTS ix_wallet_accounts_address",
    "CREATE INDEX IF NOT EXISTS ix_wallet_accounts_address ON wallet_accounts (address)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_wallet_accounts_owner_address "
    "ON wallet_accounts (owner_id, address)",
    # A book can be keyed to the Base wallet the user already connected in
    # their own LLM: one address, one book, no key to copy.
    "ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS wallet_address VARCHAR(64)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_api_keys_wallet_address "
    "ON api_keys (wallet_address) WHERE wallet_address IS NOT NULL",
    # Slippage carried into every prepared swap leg.
    "ALTER TABLE execution_legs ADD COLUMN IF NOT EXISTS min_out_base_units BIGINT",
    "ALTER TABLE execution_legs ADD COLUMN IF NOT EXISTS slippage_bps NUMERIC(8, 2)",
    # A per-user agent wallet the manager signs with (automatic execution).
    "CREATE TABLE IF NOT EXISTS agent_wallets ("
    " id SERIAL PRIMARY KEY,"
    " owner_id INTEGER NOT NULL UNIQUE,"
    " address VARCHAR(64) NOT NULL,"
    " keystore TEXT NOT NULL,"
    " enabled BOOLEAN NOT NULL DEFAULT TRUE,"
    " created_at TIMESTAMPTZ DEFAULT now(),"
    " last_used_at TIMESTAMPTZ)",
    "CREATE INDEX IF NOT EXISTS ix_agent_wallets_owner_id ON agent_wallets (owner_id)",
]


def ensure_schema() -> None:
    with engine.begin() as conn:
        for stmt in _STATEMENTS:
            try:
                conn.execute(text(stmt))
            except Exception:  # noqa: BLE001 - one failed patch must not stop startup
                log.exception("schema patch failed: %s", stmt)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    from .db import Base
    from .models import *  # noqa: F401,F403 - register every table
    from .db import engine

    ensure_schema()
    Base.metadata.create_all(engine)
    print("schema up to date")
