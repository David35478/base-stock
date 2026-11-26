"""Deterministic portfolio math. Never an LLM."""

from dataclasses import dataclass

BOOKS = ("strategic", "tactical", "cash")
CASH_USD_PRICE = 1.0


@dataclass(frozen=True)
class Position:
    book: str
    asset_address: str | None  # None for cash
    symbol: str | None
    quantity: float
    reference_price: float | None  # None => priced unavailable, never fabricated
    price_source: str | None = None
    price_fetched_at: str | None = None


def position_value(p: Position) -> float | None:
    if p.book == "cash":
        return p.quantity * CASH_USD_PRICE
    if p.reference_price is None:
        return None
    return p.quantity * p.reference_price


def portfolio_summary(positions: list[Position]) -> dict:
    """Returns total value and per-book weights. Positions without a live
    reference price are reported as unpriced, never given a made-up value."""
    priced: list[tuple[Position, float]] = []
    unpriced = 0
    for p in positions:
        v = position_value(p)
        if v is None:
            unpriced += 1
        else:
            priced.append((p, v))

    if not priced:
        raise ValueError("no priced positions; refusing to fabricate a portfolio value")

    total = sum(v for _, v in priced)
    allocation = {book: 0.0 for book in BOOKS}
    for p, v in priced:
        allocation[p.book] += v

    return {
        "total_value_usd": total,
        "unpriced_positions": unpriced,
        "allocation_usd": allocation,
        "weights": {k: v / total for k, v in allocation.items()},
    }
