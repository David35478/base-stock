from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Asset(Base):
    __tablename__ = "assets"

    contract_address: Mapped[str] = mapped_column(String(64), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(Text)
    decimals: Mapped[int] = mapped_column(Integer)
    icon_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    isin: Mapped[str | None] = mapped_column(String(16), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_supply: Mapped[float | None] = mapped_column(Numeric(38, 8), nullable=True)
    chain: Mapped[str] = mapped_column(String(32), default="base")
    source: Mapped[str] = mapped_column(String(64))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    data: Mapped[dict] = mapped_column(JSONB, default=dict)


class ApiKey(Base):
    """One book per user; its id is the owner id of that user's book.

    A user joins either with a personal key (`POST /api/keys`) or with the Base
    wallet address they already connected in their own LLM: a wallet-scoped row
    stores that address in `wallet_address` and a deterministic key hash, so the
    same wallet always resolves to the same book and needs no key at all.
    """

    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    prefix: Mapped[str] = mapped_column(String(16))
    label: Mapped[str] = mapped_column(String(64), default="")
    wallet_address: Mapped[str | None] = mapped_column(String(64), nullable=True,
                                                       unique=True, index=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Holding(Base):
    __tablename__ = "holdings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                          server_default="0", index=True)
    book: Mapped[str] = mapped_column(String(16))  # strategic | tactical | cash
    asset_address: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("assets.contract_address"), nullable=True
    )
    quantity: Mapped[float] = mapped_column(Numeric(38, 8))
    label: Mapped[str] = mapped_column(String(16), default="demo")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DecisionRow(Base):
    __tablename__ = "cio_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("agent_runs.id"), nullable=False)
    asset_address: Mapped[str] = mapped_column(String, nullable=False)
    symbol: Mapped[str | None] = mapped_column(String, nullable=True)
    verdict: Mapped[str] = mapped_column(String, nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(6, 4), nullable=False)
    score: Mapped[float] = mapped_column(Numeric(8, 4), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )


class ProposalRow(Base):
    __tablename__ = "rebalance_proposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                          server_default="0", index=True)
    drift_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    plan_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    cio_gate: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )


class WalletAccount(Base):
    """A connected (read-only) Base wallet tracked by one owner's book."""

    __tablename__ = "wallet_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                          server_default="0", index=True)
    address: Mapped[str] = mapped_column(String(64), index=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    autopilot: Mapped[bool] = mapped_column(Boolean, default=False)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=60)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AgentWallet(Base):
    """The user's own separate agent wallet: the manager signs swaps with it.

    `keystore` is an eth-account keystore JSON (scrypt) under a deployment
    secret; the private key is never stored in clear text or returned.
    """

    __tablename__ = "agent_wallets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, unique=True,
                                          index=True)
    address: Mapped[str] = mapped_column(String(64))
    keystore: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExecutionLeg(Base):
    """One swap leg of a wallet-mode proposal execution, via Coinbase Wallet MCP.

    `from_amount_base_units` is the exact integer sent to the swap tool;
    raw_response keeps the server's own answer (tx hash when present). The
    book is never updated from an execution: the wallet's on-chain balances
    are the source of truth and arrive through the read-only sync.
    """

    __tablename__ = "execution_legs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("rebalance_proposals.id"), index=True
    )
    symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    book: Mapped[str] = mapped_column(String(16))
    side: Mapped[str] = mapped_column(String(8))
    from_token: Mapped[str] = mapped_column(String(64))
    to_token: Mapped[str] = mapped_column(String(64))
    from_amount_base_units: Mapped[int] = mapped_column(BigInteger, nullable=False)
    min_out_base_units: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    slippage_bps: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    notional_usd_estimate: Mapped[float] = mapped_column(Numeric(20, 2))
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|confirmed|failed
    tx_hash: Mapped[str | None] = mapped_column(String(80), nullable=True)
    raw_response: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                          server_default="0", index=True)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AgentRun(Base):
    """Checkpointed research run: state JSON is persisted after every node."""

    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_address: Mapped[str] = mapped_column(
        String(64), ForeignKey("assets.contract_address"), index=True
    )
    symbol: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="running")
    state: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class AgentReportRow(Base):
    """One validated agent output, append-only for auditability."""

    __tablename__ = "agent_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True
    )
    agent: Mapped[str] = mapped_column(String(32))
    stance: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(16))
    data_quality: Mapped[str] = mapped_column(String(16))
    output: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OwnerPolicy(Base):
    """Per-user policy: target weights, rebalance band, risk limits, webhook.

    One row per owner, created on first write. A missing row means "use the
    shipped defaults", so existing books keep working unchanged.
    """

    __tablename__ = "owner_policies"

    owner_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    targets: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    band: Mapped[float | None] = mapped_column(Numeric(6, 4), nullable=True)
    risk: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    webhook_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class CostBasis(Base):
    """Average-cost book per owner and asset, fed by confirmed executions.

    `quantity` and `cost_usd` track the open position; `realized_pnl_usd`
    accumulates across sells. Cash (USDC) is not tracked here.
    """

    __tablename__ = "cost_basis"

    owner_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asset_address: Mapped[str] = mapped_column(String(64), primary_key=True)
    symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    quantity: Mapped[float] = mapped_column(Numeric(30, 10), default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(20, 6), default=0)
    realized_pnl_usd: Mapped[float] = mapped_column(Numeric(20, 6), default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class StandingOrder(Base):
    """A limit order or a DCA schedule that the agent evaluates for one owner.

    kind: limit_buy (price <= trigger), limit_sell (price >= trigger),
    dca_buy (every interval_days). Evaluation files a pending proposal via the
    normal trading path; nothing is signed here.
    """

    __tablename__ = "standing_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16))
    symbol: Mapped[str] = mapped_column(String(32))
    asset_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    book: Mapped[str] = mapped_column(String(16), default="strategic")
    trigger_price: Mapped[float | None] = mapped_column(Numeric(20, 8), nullable=True)
    notional_usd: Mapped[float | None] = mapped_column(Numeric(20, 2), nullable=True)
    quantity: Mapped[float | None] = mapped_column(Numeric(30, 10), nullable=True)
    interval_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_proposal_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
