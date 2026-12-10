"""Cost basis and P&L from confirmed executions.

The chain is the source of truth for *what* is held; this module answers what
it *cost*. Each confirmed leg updates a per-owner, per-asset average-cost row:
a buy adds quantity and cost, a sell realises (proceeds - average cost) and
reduces both. Unrealised P&L is marked against the current reference price.

Nothing here signs or trades; it is pure bookkeeping over recorded legs.
"""

from sqlalchemy.orm import Session

from . import portfolio
from .models import CostBasis, ExecutionLeg, ProposalRow


def record_confirmed(db: Session, proposal: ProposalRow, legs: list[ExecutionLeg]) -> None:
    """Apply newly confirmed legs to the owner's cost-basis book (idempotent per
    call: pass only legs that just moved to `confirmed`)."""
    orders = proposal.plan_payload.get("orders", []) or []
    by_key = {}
    for o in orders:
        if o.get("asset_address") and o.get("symbol"):
            by_key[(str(o["symbol"]), o.get("side"))] = o
    for leg in legs:
        order = by_key.get((leg.symbol, leg.side))
        if order is None:
            continue
        address = str(order["asset_address"]).lower()
        qty = float(order.get("quantity") or 0)
        notional = float(order.get("notional_usd") or 0)
        if qty <= 0 or notional <= 0:
            continue
        row = db.get(CostBasis, (proposal.owner_id, address))
        if row is None:
            row = CostBasis(owner_id=proposal.owner_id, asset_address=address,
                            symbol=leg.symbol)
            db.add(row)
        if leg.side == "buy":
            row.quantity = float(row.quantity or 0) + qty
            row.cost_usd = float(row.cost_usd or 0) + notional
        else:
            held = float(row.quantity or 0)
            sold = min(qty, held) if held > 0 else qty
            average = (float(row.cost_usd or 0) / held) if held > 0 else notional / qty
            row.realized_pnl_usd = (float(row.realized_pnl_usd or 0)
                                    + notional - average * sold)
            row.cost_usd = max(0.0, float(row.cost_usd or 0) - average * sold)
            row.quantity = max(0.0, held - sold)
        row.symbol = row.symbol or leg.symbol


def report(db: Session, owner_id: int) -> dict:
    """Realised and unrealised P&L, marked against the current reference prices.

    Positions come from the tracked book; an asset with cost basis but no
    holding row yet (a trade recorded before the next chain sync) is still
    shown, using its basis quantity.
    """
    positions = portfolio.load_positions(db, owner_id=owner_id)
    prices, _, _ = portfolio.reference_prices()
    basis = {b.asset_address: b for b in
             db.query(CostBasis).filter(CostBasis.owner_id == owner_id).all()}
    held = {(str(p.asset_address).lower() if p.asset_address else None): p
            for p in positions if p.book != "cash"}
    marks: list[dict] = []
    unrealized = 0.0

    def mark(address: str, symbol: str, quantity: float, price: float | None,
             row: CostBasis | None) -> None:
        nonlocal unrealized
        cost = float(row.cost_usd or 0) if row else 0.0
        value = quantity * price if price is not None else None
        pnl = None if value is None else value - cost
        if pnl is not None:
            unrealized += pnl
        marks.append({
            "symbol": symbol, "asset_address": address,
            "quantity": quantity, "cost_basis_usd": round(cost, 2),
            "market_value_usd": None if value is None else round(value, 2),
            "unrealized_pnl_usd": None if pnl is None else round(pnl, 2),
            "realized_pnl_usd": round(float(row.realized_pnl_usd or 0), 2) if row else 0.0,
        })

    for address, p in held.items():
        mark(address or "", p.symbol, float(p.quantity),
             None if p.reference_price is None else float(p.reference_price),
             basis.get(address))
    for address, row in basis.items():
        if address in held or float(row.quantity or 0) <= 0:
            continue
        mark(address, row.symbol or address[:8], float(row.quantity),
             prices.get(address), row)

    realized = sum(m["realized_pnl_usd"] for m in marks)
    return {
        "positions": marks,
        "realized_pnl_usd": round(realized, 2),
        "unrealized_pnl_usd": round(unrealized, 2),
        "total_pnl_usd": round(realized + unrealized, 2),
        "note": ("cost basis starts from the first execution recorded after this "
                 "feature shipped; earlier holdings show cost 0 until traded"),
    }
