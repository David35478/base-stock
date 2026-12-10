"""Allocation engine: targets, drift, and the deterministic trade planner.

Everything here is fixed-rule Python over priced positions — never the LLM.
Targets are per book (weights must sum to 1.0 per book; the cash book is
always 100% USDC). The planner emits orders only when drift exceeds the
band, sizes trades against labeled snapshot prices, and refuses to trade
assets that are unpriced or outside the tradable universe.
"""

from dataclasses import dataclass

from . import calc

# Default target allocation (policy, not a market call): Strategic 40%
# NVDAc / 20% AAPLc / 40% cash; Tactical 50% AMDc / 50% cash. Cash book is
# 100% USDC by construction. Thresholds: rebalance a position when its share
# of the book drifts more than BAND off target, and never plan a trade below
# MIN_ORDER_USD.
TARGETS: dict[str, dict[str, float]] = {
    "strategic": {"NVDAc": 0.40, "AAPLc": 0.20},
    "tactical": {"AMDc": 0.50},
    "cash": {},
}
BAND = 0.05
MIN_ORDER_USD = 25.0
MAX_ORDERS = 10

# Slippage model from the Phase-0 discovery pool math: linear impact vs pool
# depth, floor at the Aerodrome fee tier. Labeled estimate, not a quote.
FEE_BPS = 3.0


def drift(positions: list[calc.Position],
          targets: dict[str, dict[str, float]] | None = None,
          band: float | None = None) -> list[dict]:
    """Per-book drift rows: current weight vs target and the gap.

    `targets` and `band` default to the shipped policy; a caller with a
    per-user policy passes its own so the same math serves every book.
    """
    policy = targets if targets is not None else TARGETS
    threshold = band if band is not None else BAND
    try:
        summary = calc.portfolio_summary(positions)
    except ValueError:
        return []
    rows: list[dict] = []
    for book in calc.BOOKS:
        book_value = summary["allocation_usd"][book]
        targets = policy.get(book, {})
        holdings: dict[str, float] = {}
        for p in positions:
            if p.book != book:
                continue
            v = calc.position_value(p)
            if v is None:
                continue
            key = p.symbol or p.asset_address or "unknown"
            holdings[key] = holdings.get(key, 0.0) + v
        for key, value in sorted(holdings.items()):
            weight = value / book_value if book_value > 0 else 0.0
            target = targets.get(key)
            if target is None:
                rows.append({
                    "book": book, "symbol": key, "weight": round(weight, 4),
                    "target": None, "gap": None, "drifted": weight > threshold,
                    "note": "off-policy holding: no target set",
                })
            else:
                gap = round(weight - target, 4)
                rows.append({
                    "book": book, "symbol": key, "weight": round(weight, 4),
                    "target": target, "gap": gap, "drifted": abs(gap) > threshold,
                    "note": None,
                })
        # targets with no holding at all
        for key, target in sorted(targets.items()):
            if key not in holdings:
                rows.append({
                    "book": book, "symbol": key, "weight": 0.0,
                    "target": target, "gap": -target, "drifted": abs(target) > threshold,
                    "note": "target has no holding",
                })
    return rows


@dataclass(frozen=True)
class Order:
    book: str
    symbol: str | None
    asset_address: str | None
    side: str  # "buy" | "sell"
    quantity: float
    notional_usd: float
    est_impact_bps: float
    reason: str

    def as_dict(self) -> dict:
        return {
            "book": self.book, "symbol": self.symbol,
            "asset_address": self.asset_address, "side": self.side,
            "quantity": round(self.quantity, 8),
            "notional_usd": round(self.notional_usd, 2),
            "est_impact_bps": self.est_impact_bps, "reason": self.reason,
        }


def est_impact_bps(notional_usd: float, pool_liquidity_usd: float | None) -> float:
    """Labeled slippage estimate: fee floor plus a linear term as the order
    eats into pool depth (5 bps per 1% of pool). Deep pool ≈ fee only."""
    if pool_liquidity_usd is None or pool_liquidity_usd <= 0:
        return FEE_BPS
    share = notional_usd / pool_liquidity_usd
    return round(FEE_BPS + share * 5_000, 2)


def plan(positions: list[calc.Position], universe_rows: list[dict] | None,
         targets: dict[str, dict[str, float]] | None = None,
         band: float | None = None) -> dict:
    """Deterministic trade plan: sell drifted overweight, buy drifted
    underweight, funded by the cash book. Returns orders plus the projected
    post-trade weights. No order is planned for unpriced assets."""
    try:
        summary = calc.portfolio_summary(positions)
    except ValueError:
        return {"orders": [], "note": "portfolio has no priced positions", "post": None}

    universe: dict[str, dict] = {}
    if universe_rows:
        universe = {r["address"].lower(): r for r in universe_rows
                    if isinstance(r, dict) and r.get("address")}

    total = summary["total_value_usd"]
    # Consolidated target at the whole-portfolio level: book targets scaled by
    # the book's own share... the books are funded independently, so drift is
    # planned per book, with the cash book as the funding source.
    sells: list[Order] = []
    buys: list[Order] = []
    skipped: list[dict] = []
    cash_usd = summary["allocation_usd"].get("cash", 0.0)
    prices: dict[str, tuple[str | None, float]] = {}
    for p in positions:
        if p.book != "cash" and p.reference_price is not None and p.symbol:
            prices[p.symbol] = (p.asset_address, p.reference_price)
    # A target with no holding has no position to take a price from; without a
    # fallback it could never be bought, so a drifted-empty sleeve would stay
    # empty forever. Labeled snapshot prices cover exactly that case.
    snapshot = {r["ticker"]: r for r in universe.values() if r.get("ticker")}

    for row in drift(positions, targets=targets, band=band):
        if row["note"] and "off-policy" in row["note"]:
            continue
        if row["symbol"].startswith("USDC"):
            continue
        if not row["drifted"]:
            continue
        book_value = summary["allocation_usd"][row["book"]]
        # An empty sleeve has no value of its own — size a drifted-empty book
        # against the cash that funds it, or a wallet holding only USDC could
        # never enter the policy allocation.
        basis = book_value if book_value > 0 else cash_usd
        gap_usd = (row["gap"] or 0.0) * basis
        if abs(gap_usd) < MIN_ORDER_USD:
            skipped.append({
                "symbol": row["symbol"], "gap_usd": round(gap_usd, 2),
                "reason": f"drift ${abs(gap_usd):.2f} is below the ${MIN_ORDER_USD:.0f} minimum order size",
            })
            continue
        sym = row["symbol"]
        price_info = prices.get(sym)
        if price_info is None:
            snap = snapshot.get(sym)
            if snap and snap.get("dex_price"):
                price_info = (snap["address"], float(snap["dex_price"]))
        if price_info is None or price_info[1] <= 0:
            continue
        address, price = price_info
        side = "sell" if gap_usd > 0 else "buy"
        quantity = abs(gap_usd) / price
        pool = universe.get((address or "").lower(), {}).get("pool_liquidity_usd")
        order = Order(
            book=row["book"], symbol=sym, asset_address=address, side=side,
            quantity=quantity, notional_usd=abs(gap_usd),
            est_impact_bps=est_impact_bps(abs(gap_usd), pool),
            reason=f"{row['book']} {sym} at {row['weight']:.0%} vs target "
                   f"{(row['target'] or 0):.0%} (gap {row['gap']:+.0%})",
        )
        (sells if side == "sell" else buys).append(order)

    sells.sort(key=lambda o: (-o.notional_usd, o.symbol or ""))
    buys.sort(key=lambda o: (-o.notional_usd, o.symbol or ""))

    # The cash book funds the buys: sells settle into USDC, buys spend it.
    # Never plan to spend cash the wallet does not have.
    budget = cash_usd + sum(o.notional_usd for o in sells)
    funded: list[Order] = []
    for o in buys:
        if budget < MIN_ORDER_USD:
            skipped.append({
                "symbol": o.symbol, "gap_usd": round(o.notional_usd, 2),
                "reason": "not enough cash to fund this buy",
            })
            continue
        if o.notional_usd > budget:
            trimmed = budget
            o = Order(
                book=o.book, symbol=o.symbol, asset_address=o.asset_address,
                side=o.side, quantity=trimmed / (o.notional_usd / o.quantity),
                notional_usd=trimmed, est_impact_bps=o.est_impact_bps,
                reason=o.reason + " (trimmed to available cash)",
            )
        funded.append(o)
        budget -= o.notional_usd
    buys = funded

    orders = (sells + buys)[:MAX_ORDERS]

    net = round(sum(o.notional_usd for o in sells) - sum(o.notional_usd for o in buys), 2)
    return {
        "orders": [o.as_dict() for o in orders],
        "net_cash_usd": net,
        "skipped": skipped,
        "post": {  # projection assumes orders fill at reference prices
            "note": "projection assumes orders fill at labeled reference prices; not a quote",
        },
        "sources": ["holdings_db", "discovery_snapshot"],
    }
