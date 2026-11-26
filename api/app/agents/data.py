"""Grounded data context for agent runs.

The runner loads every dataset an agent is allowed to see. Each dataset
carries its own provenance (source system + fetched_at), and agents cite
SourceRefs into these datasets. Anything not loaded here cannot be cited,
which is what makes fabricated sources structurally impossible.
"""

import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select

from ..config import UNIVERSE_PATH
from ..models import Asset

logger = logging.getLogger(__name__)

STALE_SECONDS = 6 * 60 * 60  # snapshot older than this marks reports "stale"


@dataclass
class Dataset:
    name: str
    source_system: str
    fetched_at: datetime | None
    payload: dict | None = None  # asset row payload / snapshot entry
    quality: str = "unavailable"  # live | snapshot | stale | unavailable


@dataclass
class ResearchContext:
    address: str
    symbol: str
    datasets: dict[str, Dataset] = field(default_factory=dict)

    def cite(self, dataset_name: str) -> list:
        ds = self.datasets.get(dataset_name)
        if ds is None or ds.quality == "unavailable":
            return []
        from .state import SourceRef

        return [
            SourceRef(
                dataset=ds.name,
                ref=self.address,
                source_system=ds.source_system,
                fetched_at=ds.fetched_at,
            )
        ]


def _load_universe_entry(address: str) -> dict | None:
    if not os.path.exists(UNIVERSE_PATH):
        return None
    with open(UNIVERSE_PATH) as fh:
        entries = json.load(fh)
    for entry in entries:
        if entry.get("address", "").lower() == address.lower():
            return entry
    return None


def _snapshot_fetched_at() -> datetime | None:
    try:
        return datetime.fromtimestamp(os.path.getmtime(UNIVERSE_PATH)).replace(
            tzinfo=None
        )
    except OSError:
        return None


def load_context(db, address: str) -> ResearchContext | None:
    """Load the asset row and discovery snapshot for one address."""
    asset = db.scalar(
        select(Asset).where(func.lower(Asset.contract_address) == address.lower())
    )
    if asset is None:
        return None
    ctx = ResearchContext(address=asset.contract_address, symbol=asset.symbol)

    asset_age = 0.0
    if asset.fetched_at is not None:
        asset_age = (
            datetime.utcnow() - asset.fetched_at.replace(tzinfo=None)
        ).total_seconds()
    asset_quality = "live" if asset.source == "coinbase_api" else "stale"
    if asset_quality == "live" and asset_age > STALE_SECONDS:
        asset_quality = "stale"
    ctx.datasets["assets_db"] = Dataset(
        name="assets_db",
        source_system=asset.source,
        fetched_at=asset.fetched_at,
        payload={
            "symbol": asset.symbol,
            "name": asset.name,
            "description": asset.description,
            "isin": asset.isin,
            "total_supply": asset.total_supply,
            "decimals": asset.decimals,
            "chain": asset.chain,
        },
        quality=asset_quality,
    )

    entry = _load_universe_entry(address)
    snap_at = _snapshot_fetched_at()
    if entry is not None:
        ctx.datasets["universe_snapshot"] = Dataset(
            name="universe_snapshot",
            source_system="discovery_snapshot",
            fetched_at=snap_at,
            payload=entry,
            quality="snapshot",
        )
        ctx.datasets["pools_snapshot"] = Dataset(
            name="pools_snapshot",
            source_system="discovery_snapshot",
            fetched_at=snap_at,
            payload=entry,
            quality="snapshot",
        )
    else:
        for name in ("universe_snapshot", "pools_snapshot"):
            ctx.datasets[name] = Dataset(
                name=name, source_system="discovery_snapshot", fetched_at=None,
                quality="unavailable",
            )
    return ctx
