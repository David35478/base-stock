from datetime import datetime

from pydantic import BaseModel, field_validator


class AssetOut(BaseModel):
    contract_address: str
    symbol: str
    name: str
    decimals: int
    icon_url: str | None
    isin: str | None
    description: str | None
    total_supply: float | None
    chain: str
    source: str
    fetched_at: datetime


class HoldingIn(BaseModel):
    book: str
    asset_address: str | None = None
    quantity: float

    @field_validator("book")
    @classmethod
    def book_valid(cls, v: str) -> str:
        v = v.lower()
        if v not in ("strategic", "tactical", "cash"):
            raise ValueError("book must be strategic, tactical or cash")
        return v

    @field_validator("quantity")
    @classmethod
    def quantity_positive(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("quantity must be positive")
        return v


class HoldingOut(BaseModel):
    id: int
    book: str
    asset_address: str | None
    symbol: str | None
    quantity: float
    label: str
    reference_price: float | None
    price_source: str | None
    value_usd: float | None


class PortfolioOut(BaseModel):
    label: str = "SIMULATED / DEMO"
    total_value_usd: float
    unpriced_positions: int
    allocation_usd: dict[str, float]
    weights: dict[str, float]
    holdings: list[HoldingOut]


class WalletConnectIn(BaseModel):
    address: str
    message: str | None = None
    signature: str | None = None

    @field_validator("address")
    @classmethod
    def _addr(cls, v: str) -> str:
        v = v.strip().lower()
        if not v.startswith("0x") or len(v) != 42:
            raise ValueError("expected a 20-byte EVM address (0x + 40 hex)")
        return v


class WalletStatusOut(BaseModel):
    address: str | None
    verified: bool = False
    autopilot: bool = False
    interval_minutes: int = 60
    last_sync_at: str | None = None
    last_scan_at: str | None = None
    positions: int = 0
    total_value_usd: float | None = None
    network: str = "base:8453"
    execution: str = "none — read-only tracking; proposals need your approval"


class AutopilotIn(BaseModel):
    enabled: bool
    interval_minutes: int = 60


class ProposalApproveIn(BaseModel):
    """Approval mode: `simulated` (default) applies to the tracked book;
    `wallet` executes real swaps through Coinbase Wallet MCP (the user's
    own wallet signs every swap; never enabled by default)."""
    mode: str = "simulated"

    @field_validator("mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        v = v.lower()
        if v not in ("simulated", "wallet", "auto"):
            raise ValueError("mode must be 'simulated', 'wallet' or 'auto'")
        return v


class AgentWalletIn(BaseModel):
    """The private key of the user's own separate agent wallet. It is encrypted
    at rest, never returned, and used only to sign the swaps the user asked for
    (the manager executes them automatically with it)."""
    private_key: str
    enabled: bool = True


class AgentWalletEnabledIn(BaseModel):
    enabled: bool


class TradeIn(BaseModel):
    """A buy or sell on the user's connected wallet. An order is sized in
    dollars (`notional_usd`) or, for a sell, in token quantity."""
    side: str
    symbol: str | None = None
    asset_address: str | None = None
    notional_usd: float | None = None
    quantity: float | None = None
    book: str = "strategic"
    allow_stale: bool = False

    @field_validator("side")
    @classmethod
    def _side(cls, v: str) -> str:
        v = (v or "").strip().lower()
        if v not in ("buy", "sell"):
            raise ValueError("side must be 'buy' or 'sell'")
        return v

    @field_validator("book")
    @classmethod
    def _book(cls, v: str) -> str:
        v = (v or "strategic").strip().lower()
        if v not in ("strategic", "tactical", "cash"):
            raise ValueError("book must be strategic, tactical or cash")
        return v


class ExecutionRecordIn(BaseModel):
    """What the user's wallet reported for each prepared swap leg."""
    results: list[dict]


class RebalanceIn(BaseModel):
    """`wallet` in the body is only a fallback; the request header wins."""
    wallet: str | None = None


class PolicyTargetsIn(BaseModel):
    """Target weights per book: {book: {symbol: weight}}. The remainder of a
    book is cash; weights must not exceed 1.0 per book."""
    targets: dict
    band: float | None = None


class PolicyRiskIn(BaseModel):
    """Risk limits in dollars (and max_position_pct as a fraction)."""
    risk: dict


class PolicyNotifyIn(BaseModel):
    """Per-owner webhook; send an empty string to turn notifications off."""
    webhook_url: str = ""


class StandingOrderIn(BaseModel):
    """A limit order (kind limit_buy/limit_sell) or a DCA schedule (dca_buy)."""
    kind: str
    symbol: str
    book: str = "strategic"
    notional_usd: float | None = None
    quantity: float | None = None
    trigger_price: float | None = None
    interval_days: int | None = None


class KeyIn(BaseModel):
    """Optional label for a new personal API key ("my laptop", "phone"...)."""

    label: str = ""

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        return (v or "").strip()[:64]
