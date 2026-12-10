"""Per-user policy: target allocation, rebalance band, risk limits, webhook.

Every book runs on its own policy row. A missing row means the shipped
defaults (``allocation.TARGETS`` / ``BAND`` / ``DEFAULT_RISK``), so an owner
who never wrote a policy behaves exactly as before.

Weights are per book and must not exceed 1.0; the remainder of a book is cash.
The cash book itself has no weights — it is USDC by construction.
"""

from sqlalchemy.orm import Session

from . import allocation
from .calc import BOOKS
from .models import OwnerPolicy

DEFAULT_RISK: dict[str, float] = {
    # Largest single order, in dollars.
    "max_order_usd": 5_000.0,
    # Largest total traded notional per rolling 24 hours, in dollars.
    "max_daily_usd": 25_000.0,
    # Largest single position as a share of the whole book after a buy.
    "max_position_pct": 0.60,
}


def _row(db: Session, owner_id: int, create: bool = False) -> OwnerPolicy | None:
    row = db.get(OwnerPolicy, owner_id)
    if row is None and create:
        row = OwnerPolicy(owner_id=owner_id)
        db.add(row)
        db.flush()
    return row


def targets(db: Session, owner_id: int) -> dict[str, dict[str, float]]:
    row = _row(db, owner_id)
    return dict(row.targets) if row and row.targets else allocation.TARGETS


def band(db: Session, owner_id: int) -> float:
    row = _row(db, owner_id)
    return float(row.band) if row and row.band is not None else allocation.BAND


def risk(db: Session, owner_id: int) -> dict[str, float]:
    row = _row(db, owner_id)
    merged = dict(DEFAULT_RISK)
    if row and row.risk:
        merged.update({k: float(v) for k, v in row.risk.items()})
    return merged


def webhook(db: Session, owner_id: int) -> str | None:
    row = _row(db, owner_id)
    return row.webhook_url if row else None


def validate_targets(raw: dict) -> dict[str, dict[str, float]]:
    """Weights per book: known book names, 0 <= weight <= 1, sum <= 1 each."""
    if not isinstance(raw, dict) or not raw:
        raise ValueError("targets must be an object of {book: {symbol: weight}}")
    clean: dict[str, dict[str, float]] = {}
    for book, weights in raw.items():
        if book not in BOOKS:
            raise ValueError(f"unknown book {book!r}; use one of {', '.join(BOOKS)}")
        if not isinstance(weights, dict):
            raise ValueError(f"targets[{book}] must be an object of symbol -> weight")
        if book == "cash" and weights:
            raise ValueError("the cash book is USDC by construction; leave targets.cash empty")
        book_weights: dict[str, float] = {}
        for symbol, weight in weights.items():
            try:
                w = float(weight)
            except (TypeError, ValueError):
                raise ValueError(f"weight for {symbol} must be a number")
            if not 0 <= w <= 1:
                raise ValueError(f"weight for {symbol} must be between 0 and 1")
            book_weights[str(symbol)] = w
        total = round(sum(book_weights.values()), 9)
        if total > 1.0:
            raise ValueError(
                f"targets.{book} sums to {total:.4f}; weights must sum to at most 1.0 "
                "(the remainder is cash)")
        clean[book] = book_weights
    return clean


def set_targets(db: Session, owner_id: int, targets_raw: dict,
                band_raw: float | None = None) -> dict:
    clean = validate_targets(targets_raw)
    row = _row(db, owner_id, create=True)
    row.targets = clean
    if band_raw is not None:
        band_value = float(band_raw)
        if not 0 < band_value <= 1:
            raise ValueError("band must be a fraction between 0 and 1 (0.05 = 5%)")
        row.band = band_value
    db.commit()
    return {"targets": targets(db, owner_id), "band": band(db, owner_id)}


def validate_risk(raw: dict) -> dict[str, float]:
    if not isinstance(raw, dict) or not raw:
        raise ValueError("risk must be an object with at least one limit")
    clean: dict[str, float] = {}
    for key, value in raw.items():
        if key not in DEFAULT_RISK:
            raise ValueError(f"unknown risk limit {key!r}; "
                             f"use {', '.join(sorted(DEFAULT_RISK))}")
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"risk.{key} must be a number")
        if v < 0:
            raise ValueError(f"risk.{key} must not be negative")
        if key == "max_position_pct" and not 0 < v <= 1:
            raise ValueError("risk.max_position_pct must be between 0 and 1")
        clean[key] = v
    return clean


def set_risk(db: Session, owner_id: int, raw: dict) -> dict[str, float]:
    clean = validate_risk(raw)
    row = _row(db, owner_id, create=True)
    merged = dict(row.risk or {})
    merged.update(clean)
    row.risk = merged
    db.commit()
    return risk(db, owner_id)


def validate_webhook(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("webhook_url must start with http:// or https://")
    if len(url) > 500:
        raise ValueError("webhook_url is too long (max 500 characters)")
    return url


def set_webhook(db: Session, owner_id: int, url: str) -> str:
    clean = validate_webhook(url)
    row = _row(db, owner_id, create=True)
    row.webhook_url = clean or None
    db.commit()
    return clean


def summarize(db: Session, owner_id: int) -> dict:
    return {
        "targets": targets(db, owner_id),
        "band": band(db, owner_id),
        "risk": risk(db, owner_id),
        "notify_url": webhook(db, owner_id),
    }
