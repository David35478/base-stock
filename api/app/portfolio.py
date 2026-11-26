"""Portfolio position loading shared by the API and the agent graph."""

import json

from sqlalchemy.orm import Session

from . import calc
from .config import UNIVERSE_PATH
from .models import Asset, Holding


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


def load_positions(db: Session) -> list[calc.Position]:
    prices, source, _ = reference_prices()
    addresses = [h.asset_address for h in db.query(Holding).all() if h.asset_address]
    assets = {a.contract_address: a for a in db.query(Asset).filter(Asset.contract_address.in_(addresses or [""]))}
    out = []
    for h in db.query(Holding).order_by(Holding.id).all():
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
