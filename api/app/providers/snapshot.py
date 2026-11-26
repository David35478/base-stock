import json

from ..config import SNAPSHOT_PATH
from .base import AssetRecord


class SnapshotProvider:
    """Labeled offline fallback: the discovery snapshot pulled from the live
    Coinbase API. Anything it serves is tagged source='discovery_snapshot'."""

    name = "discovery_snapshot"

    def __init__(self, path: str = SNAPSHOT_PATH):
        self.path = path

    def fetch_assets(self) -> list[AssetRecord]:
        with open(self.path) as f:
            items = json.load(f)
        return [
            AssetRecord(
                contract_address=i["contract_address"],
                symbol=i.get("symbol", ""),
                name=i.get("name", ""),
                decimals=int(i.get("decimals", 8)),
                icon_url=i.get("icon_url"),
                isin=i.get("isin"),
                description=i.get("description"),
                total_supply=i.get("total_supply"),
                raw=i,
            )
            for i in items
            if i.get("contract_address")
        ]
