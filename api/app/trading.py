"""Buy, sell and rebalance on the wallet the user already connected.

The manager never holds a key and never signs. Every trade is split into three
deterministic steps so the user's own wallet stays the only signer:

1. size — quantity comes from the labeled reference price (`dex_price` in the
   discovery snapshot), never from the model;
2. prepare — a pending proposal plus `execution_legs` rows carrying the exact
   `swap` arguments for the wallet MCP the user's LLM client already has
   (`wallet_address`, `from_token`, `to_token`, `from_amount`, `network`).
   A buy spends an exact USDC amount; a sell spends an exact token quantity;
3. record — the tx hashes and statuses the wallet reports are written back.
   The book is never edited from a trade: the chain is the truth and arrives
   through `wallet.sync_wallet_holdings`.

Funds are checked against the last synced wallet holdings: a sell larger than
the synced position, or a buy larger than the synced USDC, is refused. When no
sync has ever run the trade still goes ahead and the response says why the
check was skipped — a Base RPC outage must not look like an empty wallet, and
the wallet itself refuses a swap it cannot fund.
"""

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from . import allocation, execution, notify, performance, policy, portfolio, wallet
from .config import MAX_PRICE_AGE_MINUTES, SLIPPAGE_BPS
from .models import Asset, AuditLog, ExecutionLeg, Holding, ProposalRow, WalletAccount

USDC = wallet.USDC_BASE
USDC_DECIMALS = wallet.USDC_DECIMALS
MIN_TRADE_USD = 1.0
SIDES = ("buy", "sell")
TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
LEG_STATUSES = ("confirmed", "failed")


class TradeError(RuntimeError):
    pass


def _universe() -> dict[str, dict]:
    rows = portfolio.universe_rows() or []
    return {r["address"].lower(): r for r in rows
            if isinstance(r, dict) and r.get("address")}


def resolve(db: Session, query: str, allow_stale: bool = False) -> dict:
    """The tradable asset behind a ticker or contract address.

    Resolution runs against the shipped discovery snapshot (ticker, address,
    decimals, reference price, pool depth), falling back to the synced asset
    table for an address the snapshot does not carry.

    The price carries its age. A price older than `MAX_PRICE_AGE_MINUTES` is
    refused unless the caller opts in with `allow_stale=True`, because sizing a
    trade on a stale snapshot sizes the wrong quantity.
    """
    q = (query or "").strip()
    if not q:
        raise TradeError("say which tokenized stock: ticker (NVDAc) or contract address")
    uni = _universe()
    low = q.lower()
    row = None
    if low.startswith("0x"):
        row = uni.get(low)
        if row is None:
            asset = (db.query(Asset)
                       .filter(Asset.contract_address.ilike(q)).one_or_none())
            if asset is None:
                raise TradeError(f"{q} is not in the tokenized-stock universe")
            row = {"ticker": asset.symbol, "address": asset.contract_address,
                   "decimals": asset.decimals, "dex_price": None,
                   "pool_liquidity_usd": None}
    else:
        matches = [r for r in uni.values() if (r.get("ticker") or "").lower() == low]
        if len(matches) != 1:
            asset = (db.query(Asset).filter(Asset.symbol.ilike(q)).one_or_none())
            if asset is None:
                raise TradeError(
                    f"no unique tokenized stock for {q!r}; use search_markets to "
                    "get its contract address")
            row = {"ticker": asset.symbol, "address": asset.contract_address,
                   "decimals": asset.decimals, "dex_price": None,
                   "pool_liquidity_usd": None}
        else:
            row = matches[0]
    price = row.get("dex_price")
    if price is None:
        prices, _, _ = portfolio.reference_prices()
        price = prices.get(row["address"].lower())
    if not price or float(price) <= 0:
        raise TradeError(f"no reference price for {row['ticker']}; refusing to size a trade")
    age = portfolio.snapshot_age_minutes()
    stale = (MAX_PRICE_AGE_MINUTES > 0 and age is not None
             and age > MAX_PRICE_AGE_MINUTES)
    if stale and not allow_stale:
        raise TradeError(
            f"reference price for {row['ticker']} is {age / 60:.1f}h old "
            f"(limit {MAX_PRICE_AGE_MINUTES / 60:.1f}h); refresh the discovery snapshot "
            "or pass allow_stale=true to size on it deliberately")
    return {"address": row["address"], "symbol": row["ticker"],
            "decimals": int(row["decimals"]), "price": float(price),
            "liquidity_usd": row.get("pool_liquidity_usd"),
            "price_age_minutes": None if age is None else round(age, 1),
            "price_stale": bool(stale)}


def _wallet_holdings(db: Session, owner_id: int) -> tuple[dict[str, float], float, bool]:
    """Synced wallet balances: {address_lower: quantity}, USDC, and whether any
    sync has ever run for this owner."""
    rows = (db.query(Holding)
              .filter(Holding.owner_id == owner_id,
                      Holding.label == wallet.WALLET_LABEL).all())
    held: dict[str, float] = {}
    usdc = 0.0
    for h in rows:
        if h.book == "cash" or not h.asset_address:
            usdc += float(h.quantity)
        else:
            key = h.asset_address.lower()
            held[key] = held.get(key, 0.0) + float(h.quantity)
    acct = db.query(WalletAccount).filter_by(owner_id=owner_id).first()
    synced = bool(rows) or (acct is not None and acct.last_sync_at is not None)
    return held, usdc, synced


def try_sync(db: Session, owner_id: int, address: str) -> dict:
    """Refresh on-chain balances before sizing, reporting a failure instead of
    turning an RPC outage into a zero balance."""
    if not address:
        return {"status": "skipped", "reason": "no wallet address on this request"}
    try:
        result = wallet.sync_wallet_holdings(db, address, owner_id=owner_id)
    except Exception as e:
        db.rollback()
        db.add(AuditLog(owner_id=owner_id, actor="trading", action="wallet.sync_failed",
                        payload={"address": address, "error": str(e)[:200]}))
        db.commit()
        return {"status": "failed", "reason": f"balance sync failed: {e}"}
    return {"status": "ok", **result}


def size_order(db: Session, owner_id: int, side: str, query: str,
               notional_usd: float | None = None, quantity: float | None = None,
               book: str = "strategic", allow_stale: bool = False) -> dict:
    """One deterministic order: quantity = notional / reference price, checked
    against the synced wallet balance and the owner's risk limits. No model
    arithmetic enters here."""
    side = (side or "").strip().lower()
    if side not in SIDES:
        raise TradeError("side must be 'buy' or 'sell'")
    if notional_usd is None and quantity is None:
        raise TradeError("give an amount: notional_usd, or quantity for a sell")
    if notional_usd is not None and quantity is not None:
        raise TradeError("give either notional_usd or quantity, not both")
    if notional_usd is not None and float(notional_usd) < MIN_TRADE_USD:
        raise TradeError(f"minimum trade is ${MIN_TRADE_USD:.0f}")
    if quantity is not None and float(quantity) <= 0:
        raise TradeError("quantity must be positive")
    if side == "buy" and quantity is not None:
        raise TradeError("a buy is sized in dollars: give notional_usd")

    asset = resolve(db, query, allow_stale=allow_stale)
    if quantity is None:
        notional = float(notional_usd)
        qty = notional / asset["price"]
    else:
        qty = float(quantity)
        notional = qty * asset["price"]

    limits = policy.risk(db, owner_id)
    if notional > limits["max_order_usd"] + 1e-9:
        raise TradeError(
            f"${notional:.2f} exceeds the ${limits['max_order_usd']:.2f} "
            "single-order limit; split the trade or raise risk.max_order_usd")
    traded_today = _traded_last_24h(db, owner_id)
    if traded_today + notional > limits["max_daily_usd"] + 1e-9:
        raise TradeError(
            f"${notional:.2f} would bring 24h turnover to "
            f"${traded_today + notional:.2f}, over the ${limits['max_daily_usd']:.2f} "
            "daily limit")

    # Affordability first: an unfundable order is refused before policy caps.
    held, usdc, synced = _wallet_holdings(db, owner_id)
    available = held.get(asset["address"].lower(), 0.0)
    check = None
    if synced:
        if side == "sell" and qty > available + 1e-9:
            raise TradeError(
                f"you hold {available:.8f} {asset['symbol']} in the synced wallet; "
                f"refusing to sell {qty:.8f} — call sync_wallet, then retry")
        if side == "buy" and notional > usdc + 1e-9:
            raise TradeError(
                f"the synced wallet holds ${usdc:.2f} USDC; refusing a ${notional:.2f} buy")
    else:
        check = ("no synced wallet balance on record: the funds check was skipped; "
                 "the wallet refuses a swap it cannot fund")

    if side == "buy":
        _check_position_cap(db, owner_id, asset["address"].lower(), notional,
                            limits["max_position_pct"])

    return {
        "book": book, "symbol": asset["symbol"],
        "asset_address": asset["address"], "side": side,
        "quantity": round(qty, 10), "notional_usd": round(notional, 2),
        "reference_price": asset["price"],
        "price_age_minutes": asset.get("price_age_minutes"),
        "price_stale": asset.get("price_stale", False),
        "est_impact_bps": allocation.est_impact_bps(notional, asset["liquidity_usd"]),
        "reason": f"user {side} at reference price ${asset['price']:.2f}; not a quote",
        "balance_check": check,
    }


def _traded_last_24h(db: Session, owner_id: int) -> float:
    """Traded notional over the last 24 hours, from prepared execution legs."""
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    rows = (db.query(ExecutionLeg.notional_usd_estimate)
              .join(ProposalRow, ProposalRow.id == ExecutionLeg.proposal_id)
              .filter(ProposalRow.owner_id == owner_id,
                      ExecutionLeg.created_at >= since,
                      ExecutionLeg.status != "failed").all())
    return sum(float(r[0] or 0) for r in rows)


def _check_position_cap(db: Session, owner_id: int, address: str, notional: float,
                        max_pct: float) -> None:
    """A buy must not push one asset past `max_pct` of the whole book."""
    positions = portfolio.load_positions(db, owner_id)
    current = sum(float(p.quantity) * float(p.reference_price or 0)
                  for p in positions
                  if (p.asset_address or "").lower() == address)
    total = sum(float(p.quantity) * float(p.reference_price or 0) for p in positions)
    if total <= 0:
        return
    if current + notional > total * max_pct + 1e-6:
        raise TradeError(
            f"this buy would put {current + notional:.2f} of {total:.2f} "
            f"({(current + notional) / total:.0%}) in one asset, over the "
            f"{max_pct:.0%} position cap")


def _decimals(db: Session, address: str) -> int:
    row = _universe().get(address.lower())
    if row:
        return int(row["decimals"])
    asset = db.query(Asset).filter(Asset.contract_address.ilike(address)).one_or_none()
    if asset is None:
        raise TradeError(f"no decimals known for {address}; refusing to size a swap")
    return int(asset.decimals)


def prepare(db: Session, proposal: ProposalRow, wallet_address: str) -> list[ExecutionLeg]:
    """Turn a proposal's orders into pending swap legs, once (idempotent).

    A leg is the exact call the user's wallet MCP makes: `from_token` ->
    `to_token` for `from_amount` base units on Base. Buys are denominated in
    USDC (money in), sells in the token (holding out).
    """
    existing = (db.query(ExecutionLeg)
                  .filter_by(proposal_id=proposal.id)
                  .order_by(ExecutionLeg.id).all())
    if existing:
        return existing
    orders = [o for o in proposal.plan_payload.get("orders", []) if o.get("asset_address")]
    if not orders:
        raise TradeError("this proposal has no tradable orders")
    legs: list[ExecutionLeg] = []
    for o in sorted(orders, key=lambda o: 0 if o["side"] == "sell" else 1):
        addr = str(o["asset_address"]).lower()
        if o["side"] == "sell":
            amount = int(round(float(o["quantity"]) * 10 ** _decimals(db, addr)))
            from_token, to_token = addr, USDC
        else:
            amount = int(round(float(o["notional_usd"]) * 10 ** USDC_DECIMALS))
            from_token, to_token = USDC, addr
        if amount <= 0:
            raise TradeError(f"order for {o.get('symbol')} rounds to zero base units")
        decimals = _decimals(db, addr)
        if o["side"] == "sell":
            expected_out = int(round(float(o["notional_usd"]) * 10 ** USDC_DECIMALS))
        else:
            expected_out = int(round(float(o["quantity"]) * 10 ** decimals))
        min_out = int(expected_out * (1 - SLIPPAGE_BPS / 10_000)) if expected_out else None
        legs.append(ExecutionLeg(
            proposal_id=proposal.id, symbol=o.get("symbol"),
            book=o.get("book") or "strategic",
            side=o["side"], from_token=from_token, to_token=to_token,
            from_amount_base_units=amount,
            min_out_base_units=min_out, slippage_bps=SLIPPAGE_BPS,
            notional_usd_estimate=float(o["notional_usd"]), status="pending"))
    db.add_all(legs)
    db.add(AuditLog(owner_id=proposal.owner_id, actor="execution",
                    action="execution.prepared",
                    payload={"proposal_id": proposal.id, "legs": len(legs),
                             "wallet": (wallet_address or "").lower()}))
    db.commit()
    for leg in legs:
        db.refresh(leg)
    return legs


def swaps(legs: list[ExecutionLeg], wallet_address: str) -> list[dict]:
    """The exact wallet MCP `swap` call per leg, plus the id to report back."""
    return [{
        "leg_id": l.id, "side": l.side, "symbol": l.symbol,
        "wallet_address": (wallet_address or "").lower(),
        "from_token": l.from_token, "to_token": l.to_token,
        "from_amount": str(l.from_amount_base_units),
        "min_out": None if l.min_out_base_units is None else str(l.min_out_base_units),
        "slippage_bps": None if l.slippage_bps is None else float(l.slippage_bps),
        "network": "base",
        "notional_usd_estimate": float(l.notional_usd_estimate),
        "status": l.status,
        "tx_hash": l.tx_hash,
    } for l in sorted(legs, key=lambda l: l.id)]


def record(db: Session, proposal: ProposalRow, results: list[dict],
           wallet_address: str = "") -> dict:
    """Write back what the user's wallet reported: per-leg status and tx hash."""
    legs = {l.id: l for l in
            db.query(ExecutionLeg).filter_by(proposal_id=proposal.id).all()}
    if not legs:
        raise TradeError("nothing has been prepared for this proposal")
    if not results:
        raise TradeError("give at least one leg result")
    before = {l.id: l.status for l in legs.values()}
    for rep in results:
        try:
            leg_id = int(rep.get("leg_id"))
        except (TypeError, ValueError):
            raise TradeError("each result needs the integer leg_id it refers to")
        leg = legs.get(leg_id)
        if leg is None:
            raise TradeError(f"leg {leg_id} is not part of proposal {proposal.id}")
        status = str(rep.get("status") or "").lower()
        if status not in LEG_STATUSES:
            raise TradeError("status must be 'confirmed' or 'failed'")
        tx_hash = rep.get("tx_hash")
        if tx_hash and not TX_HASH_RE.match(str(tx_hash)):
            raise TradeError(f"{tx_hash!r} is not a 32-byte transaction hash")
        leg.status = status
        if tx_hash:
            leg.tx_hash = str(tx_hash)
        leg.raw_response = {k: v for k, v in rep.items() if k != "leg_id"}
    db.flush()
    statuses = [l.status for l in legs.values()]
    if "failed" in statuses:
        proposal.status = "execution_failed"
    elif all(s == "confirmed" for s in statuses):
        proposal.status = "executed"
    elif "confirmed" in statuses:
        proposal.status = "execution_partial"
    proposal.decided_at = datetime.now(timezone.utc)
    db.add(AuditLog(owner_id=proposal.owner_id, actor="execution",
                    action="execution.recorded",
                    payload={"proposal_id": proposal.id, "status": proposal.status,
                             "legs": len(statuses)}))
    newly = [l for l in legs.values()
             if l.status == "confirmed" and before.get(l.id) != "confirmed"]
    if newly:
        performance.record_confirmed(db, proposal, newly)
    db.commit()
    if proposal.status in ("executed", "execution_partial", "execution_failed"):
        notify.notify(db, proposal.owner_id, "execution." + proposal.status,
                      {"proposal_id": proposal.id})
    return {"proposal_id": proposal.id, "status": proposal.status,
            "legs": swaps(list(legs.values()),
                          wallet_address or proposal.plan_payload.get("wallet", ""))}


def _new_proposal(db: Session, owner_id: int, orders: list[dict], plan_extra: dict,
                  drift_rows: list[dict] | None = None) -> ProposalRow:
    row = ProposalRow(
        owner_id=owner_id,
        drift_payload={"rows": drift_rows or [],
                       "trigger": plan_extra.get("trigger", "trade")},
        plan_payload={**plan_extra, "orders": orders}, status="pending")
    db.add(row)
    db.flush()
    db.add(AuditLog(owner_id=owner_id, actor="allocation_engine",
                    action="proposal.created",
                    payload={"proposal_id": row.id, "orders": len(orders),
                             "trigger": plan_extra.get("trigger", "trade")}))
    db.commit()
    db.refresh(row)
    notify.notify(db, owner_id, "proposal.created",
                  {"proposal_id": row.id, "kind": plan_extra.get("kind"),
                   "trigger": plan_extra.get("trigger", "trade"),
                   "orders": len(orders)})
    return row


def trade(db: Session, owner_id: int, side: str, query: str,
          wallet_address: str = "", notional_usd: float | None = None,
          quantity: float | None = None, book: str = "strategic",
          allow_stale: bool = False) -> dict:
    """Size one order, file a pending proposal and prepare the swap legs."""
    order = size_order(db, owner_id, side, query, notional_usd, quantity, book,
                       allow_stale=allow_stale)
    proposal = _new_proposal(
        db, owner_id, [order],
        {"kind": "trade",
         "net_cash_usd": round(order["notional_usd"] * (-1 if side == "buy" else 1), 2),
         "wallet": (wallet_address or "").lower(),
         "note": "single order; the user's wallet signs the swap"})
    legs = prepare(db, proposal, wallet_address)
    auto = execution.auto_execute(db, proposal)
    out = {"proposal_id": proposal.id, "status": proposal.status,
           "order": order, "swaps": swaps(legs, wallet_address),
           "next": ("call your wallet MCP swap tool once per item in swaps "
                    "(network base), then record_execution with each leg_id, "
                    "status and tx hash")}
    if auto is not None:
        out["status"] = proposal.status
        out["auto_execution"] = auto
        out["next"] = ("nothing to sign: the agent wallet executed the swap"
                       if auto.get("confirmed") else
                       f"automatic execution failed: {auto.get('failed')}")
    return out


def cap_orders(orders: list[dict], max_order_usd: float) -> tuple[list[dict], list[dict]]:
    """Trim planned orders to the single-order limit, dropping the dust.

    A rebalance can plan a large leg; rather than refuse the whole pass, cap it
    and say so. Orders below the minimum trade after capping are skipped.
    """
    kept: list[dict] = []
    trimmed: list[dict] = []
    for o in orders:
        notional = float(o.get("notional_usd") or 0)
        if notional <= max_order_usd + 1e-9:
            kept.append(o)
            continue
        scale = max_order_usd / notional
        capped = {**o, "notional_usd": round(max_order_usd, 2),
                  "quantity": round(float(o.get("quantity") or 0) * scale, 10),
                  "reason": (o.get("reason", "") +
                             f" [capped to ${max_order_usd:.0f} single-order limit]")}
        trimmed.append({"symbol": o.get("symbol"), "side": o.get("side"),
                        "from": notional, "to": capped["notional_usd"]})
        if capped["notional_usd"] >= MIN_TRADE_USD and capped["quantity"] > 0:
            kept.append(capped)
    return kept, trimmed


def rebalance(db: Session, owner_id: int, wallet_address: str = "") -> dict:
    """One rebalancing pass on the user's own book: plan against that owner's
    targets and risk limits, file a pending proposal and prepare every swap leg.
    Nothing moves until the wallet signs."""
    positions = portfolio.load_positions(db, owner_id=owner_id)
    targets = policy.targets(db, owner_id)
    band = policy.band(db, owner_id)
    limits = policy.risk(db, owner_id)
    drift_rows = allocation.drift(positions, targets=targets, band=band)
    plan = allocation.plan(positions, portfolio.universe_rows(),
                           targets=targets, band=band)
    orders, trimmed = cap_orders(plan.get("orders", []), limits["max_order_usd"])
    if trimmed:
        plan = {**plan, "trimmed": trimmed}
    if not orders:
        return {"action": "none", "status": "within_band",
                "drift": drift_rows, "plan": plan,
                "note": "no order clears the band and minimum size; nothing to trade"}
    proposal = _new_proposal(
        db, owner_id, orders,
        {"kind": "rebalance", "net_cash_usd": plan.get("net_cash_usd"),
         "trigger": "rebalance", "wallet": (wallet_address or "").lower()},
        drift_rows)
    legs = prepare(db, proposal, wallet_address)
    auto = execution.auto_execute(db, proposal)
    out = {"action": "proposal.created", "proposal_id": proposal.id,
           "status": proposal.status, "drift": drift_rows, "plan": plan,
           "swaps": swaps(legs, wallet_address),
           "next": ("call your wallet MCP swap tool once per item in swaps "
                    "(sells first: they fund the buys), then record_execution "
                    "with each leg_id, status and tx hash")}
    if auto is not None:
        out["status"] = proposal.status
        out["auto_execution"] = auto
        out["next"] = ("nothing to sign: the agent wallet executed the swaps"
                       if auto.get("confirmed") else
                       f"automatic execution failed: {auto.get('failed')}")
    return out
