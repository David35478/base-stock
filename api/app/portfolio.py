"""Portfolio position loading shared by the API and the agent graph."""

import json
import os
import time

from sqlalchemy.orm import Session

from . import calc
from .auth import owner
from .config import UNIVERSE_PATH
from .models import Asset, Holding


def snapshot_age_minutes() -> float | None:
    """How old the discovery snapshot on disk is, in minutes.

    The price a trade is sized against comes from this file, so its age is the
    price's age. `None` means the file is missing.
    """
    try:
        return max(0.0, (time.time() - os.path.getmtime(UNIVERSE_PATH)) / 60.0)
    except OSError:
        return None


def reference_prices() -> tuple[dict[str, float], str, str]:
    """DEX reference prices from the discovery snapshot (labeled, not executable)."""
    try:
        with open(UNIVERSE_PATH) as f:
            rows = json.load(f)
        prices = {r["address"].lower(): float(r["dex_price"]) for r in rows if "dex_price" in r}
        return prices, "discovery_snapshot", "snapshot"
    except Exception:
        return {}, "unavailable", "unavailable"


def universe_rows() -> list[dict] | None:
    try:
        with open(UNIVERSE_PATH) as f:
            return json.load(f)
    except Exception:
        return None


def load_positions(db: Session, owner_id: int | None = None) -> list[calc.Position]:
    owner_id = owner() if owner_id is None else owner_id
    prices, source, _ = reference_prices()
    held = db.query(Holding).filter(Holding.owner_id == owner_id).order_by(Holding.id).all()
    addresses = [h.asset_address for h in held if h.asset_address]
    assets = {a.contract_address: a for a in db.query(Asset).filter(Asset.contract_address.in_(addresses or [""]))}
    out = []
    for h in held:
        price = None
        sym = None
        if h.book == "cash":
            price = calc.CASH_USD_PRICE
            sym = "USDC"
            source_h = "static_cash_usd"
        else:
            a = assets.get(h.asset_address)
            sym = a.symbol if a else None
            price = prices.get((h.asset_address or "").lower())
            source_h = source if price is not None else None
        out.append(calc.Position(book=h.book, asset_address=h.asset_address, symbol=sym,
                                 quantity=float(h.quantity), reference_price=price,
                                 price_source=source_h, price_fetched_at=None))
    return out
