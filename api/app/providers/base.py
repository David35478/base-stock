from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class AssetRecord:
    contract_address: str
    symbol: str
    name: str
    decimals: int
    icon_url: str | None = None
    isin: str | None = None
    description: str | None = None
    total_supply: float | None = None
    raw: dict = field(default_factory=dict)


class MarketDataProvider(Protocol):
    """Swap market-data sources without touching the agents or the UI."""

    name: str

    def fetch_assets(self) -> list[AssetRecord]: ...
