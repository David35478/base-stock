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
    """Approval mode: `simulated` (default) applies to the demo book;
    `wallet` executes real swaps through Coinbase Wallet MCP (the user's
    own wallet signs every swap; never enabled by default)."""
    mode: str = "simulated"

    @field_validator("mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        v = v.lower()
        if v not in ("simulated", "wallet"):
            raise ValueError("mode must be 'simulated' or 'wallet'")
        return v


class KeyIn(BaseModel):
    """Optional label for a new personal API key ("my laptop", "phone"...)."""

    label: str = ""

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        return (v or "").strip()[:64]
