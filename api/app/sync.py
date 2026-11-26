import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import ASSETS_STALE_SECONDS
from .models import Asset, AuditLog
from .providers import CoinbaseProvider, MarketDataProvider, SnapshotProvider

logger = logging.getLogger(__name__)


def latest_fetch(db: Session) -> datetime | None:
    row = db.execute(select(Asset.fetched_at).order_by(Asset.fetched_at.desc())).first()
    return row[0] if row else None


def assets_are_stale(db: Session) -> bool:
    last = latest_fetch(db)
    if last is None:
        return True
    age = (datetime.now(timezone.utc) - last).total_seconds()
    return age > ASSETS_STALE_SECONDS


def sync_assets(db: Session) -> dict:
    """Try the live Coinbase API; fall back to the labeled snapshot."""
    providers: list[MarketDataProvider] = [CoinbaseProvider()]
    try:
        records = providers[0].fetch_assets()
        source = providers[0].name
    except Exception as exc:  # noqa: BLE001 - provider boundary; fall back labeled
        logger.warning("coinbase provider failed (%s); using labeled snapshot", exc)
        records = SnapshotProvider().fetch_assets()
        source = SnapshotProvider.name

    now = datetime.now(timezone.utc)
    for r in records:
        row = db.get(Asset, r.contract_address)
        if row is None:
            row = Asset(contract_address=r.contract_address, source=source, fetched_at=now)
            db.add(row)
        row.symbol, row.name, row.decimals = r.symbol, r.name, r.decimals
        row.icon_url, row.isin, row.description = r.icon_url, r.isin, r.description
        row.total_supply, row.data = r.total_supply, r.raw
        row.source, row.fetched_at = source, now
    db.commit()

    db.add(AuditLog(actor="system", action="assets.sync", payload={"source": source, "count": len(records)}))
    db.commit()
    return {"source": source, "count": len(records), "fetched_at": now.isoformat()}
