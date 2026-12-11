"""Standing orders: limit buys/sells and DCA schedules, filed as proposals.

A standing order never signs by itself: on each evaluation the reference price
is compared with the trigger (limit) or the calendar with the schedule (DCA); a
match files a normal proposal through `trading.trade`. That proposal executes
automatically when the owner registered an agent wallet; otherwise the user's
own wallet signs the swap.

The evaluation is idempotent per slot: a DCA order advances `next_run_at` once
and a limit order is paused after it fires, so a double call files one proposal.

DCA schedules also run on a background loop in this process: `run_due` evaluates
every owner with an active `dca_buy` order and nothing else, so limit orders
keep their explicit `run_standing_orders` trigger.
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from . import policy, portfolio, trading
from .config import STANDING_ORDERS_INTERVAL_SECONDS
from .db import SessionLocal
from .models import ApiKey, AuditLog, StandingOrder

KINDS = ("limit_buy", "limit_sell", "dca_buy")
AUTO_KINDS = ("dca_buy",)
FIRST_RUN_DELAY_SECONDS = 30
MIN_INTERVAL_SECONDS = 60

log = logging.getLogger(__name__)


class OrderError(RuntimeError):
    pass


def create(db: Session, owner_id: int, kind: str, symbol: str,
           notional_usd: float | None = None, quantity: float | None = None,
           trigger_price: float | None = None, interval_days: int | None = None,
           book: str = "strategic") -> StandingOrder:
    kind = (kind or "").strip().lower()
    if kind not in KINDS:
        raise OrderError(f"kind must be one of {', '.join(KINDS)}")
    if not symbol:
        raise OrderError("say which tokenized stock (ticker or contract address)")
    if kind == "dca_buy":
        if not interval_days or int(interval_days) < 1:
            raise OrderError("dca_buy needs interval_days >= 1")
        if not notional_usd:
            raise OrderError("dca_buy needs notional_usd")
    else:
        if trigger_price is None or float(trigger_price) <= 0:
            raise OrderError(f"{kind} needs a positive trigger_price")
    if kind == "limit_buy" and not notional_usd:
        raise OrderError("limit_buy needs notional_usd")
    if kind == "limit_sell" and not quantity:
        raise OrderError("limit_sell needs quantity")
    asset = trading.resolve(db, symbol, allow_stale=True)
    now = datetime.now(timezone.utc)
    row = StandingOrder(
        owner_id=owner_id, kind=kind, symbol=asset["symbol"],
        asset_address=asset["address"], book=book,
        trigger_price=None if trigger_price is None else float(trigger_price),
        notional_usd=None if notional_usd is None else float(notional_usd),
        quantity=None if quantity is None else float(quantity),
        interval_days=None if interval_days is None else int(interval_days),
        next_run_at=(now + timedelta(days=int(interval_days))
                     if kind == "dca_buy" else None),
        status="active")
    db.add(row)
    db.flush()
    db.add(AuditLog(owner_id=owner_id, actor="standing_orders",
                    action="standing_order.created",
                    payload={"id": row.id, "kind": kind, "symbol": row.symbol}))
    db.commit()
    db.refresh(row)
    return row


def list_orders(db: Session, owner_id: int) -> list[dict]:
    rows = (db.query(StandingOrder)
              .filter_by(owner_id=owner_id)
              .order_by(StandingOrder.id.desc()).all())
    return [_as_dict(r) for r in rows]


def cancel(db: Session, owner_id: int, order_id: int) -> dict:
    row = db.get(StandingOrder, order_id)
    if row is None or row.owner_id != owner_id:
        raise OrderError("standing order not found")
    if row.status != "active":
        raise OrderError(f"standing order is already {row.status}")
    row.status = "cancelled"
    db.commit()
    return _as_dict(row)


def evaluate(db: Session, owner_id: int, wallet_address: str = "",
             kinds: tuple[str, ...] | None = None) -> dict:
    """Check active orders for this owner and file proposals for matches.

    `kinds` narrows the pass (the scheduler only evaluates DCA schedules); the
    default checks every active order.
    """
    query = db.query(StandingOrder).filter_by(owner_id=owner_id, status="active")
    if kinds:
        query = query.filter(StandingOrder.kind.in_(tuple(kinds)))
    rows = query.order_by(StandingOrder.id).all()
    now = datetime.now(timezone.utc)
    fired: list[dict] = []
    for row in rows:
        try:
            price = trading.resolve(db, row.asset_address, allow_stale=True)["price"]
        except trading.TradeError as e:
            fired.append({"order_id": row.id, "fired": False, "reason": str(e)})
            continue
        if row.kind == "dca_buy":
            due = row.next_run_at is None or row.next_run_at <= now
            if not due:
                fired.append({"order_id": row.id, "fired": False,
                              "reason": "not due yet"})
                continue
            result = _fire(db, owner_id, row, "buy", price, wallet_address)
        elif row.kind == "limit_buy":
            if price > float(row.trigger_price):
                fired.append({"order_id": row.id, "fired": False,
                              "reason": f"price {price:.4f} above trigger "
                                        f"{float(row.trigger_price):.4f}"})
                continue
            result = _fire(db, owner_id, row, "buy", price, wallet_address)
        else:  # limit_sell
            if price < float(row.trigger_price):
                fired.append({"order_id": row.id, "fired": False,
                              "reason": f"price {price:.4f} below trigger "
                                        f"{float(row.trigger_price):.4f}"})
                continue
            result = _fire(db, owner_id, row, "sell", price, wallet_address)
        row.last_run_at = now
        if not result.get("fired"):
            # A refused trade must not spend a DCA slot or mark a limit order
            # filled: keep it active so the next pass retries.
            db.commit()
            log.warning("standing order %s not fired: %s", row.id,
                        result.get("reason"))
            fired.append({"order_id": row.id, **result})
            continue
        if row.kind == "dca_buy":
            row.next_run_at = now + timedelta(days=int(row.interval_days or 1))
        else:
            row.status = "filled"
        db.commit()
        fired.append({"order_id": row.id, **result})
    return {"checked": len(rows), "events": fired}


def run_due() -> list[dict]:
    """One scheduler pass: evaluate due DCA schedules for every owner."""
    with SessionLocal() as db:
        owners = [r[0] for r in db.query(StandingOrder.owner_id)
                  .filter(StandingOrder.kind.in_(AUTO_KINDS),
                          StandingOrder.status == "active")
                  .distinct().all()]
    results: list[dict] = []
    for owner_id in owners:
        try:
            with SessionLocal() as db:
                address = _owner_wallet(db, owner_id)
                results.append({"owner_id": owner_id,
                                **evaluate(db, owner_id, address,
                                           kinds=AUTO_KINDS)})
        except Exception as e:  # one owner's failure never stops the pass
            log.exception("standing-order run failed for owner %s", owner_id)
            results.append({"owner_id": owner_id, "checked": 0, "events": [],
                            "error": str(e)[:200]})
    return results


def _owner_wallet(db: Session, owner_id: int) -> str:
    row = db.get(ApiKey, owner_id)
    return (row.wallet_address or "").lower() if row else ""


async def _loop() -> None:
    await asyncio.sleep(FIRST_RUN_DELAY_SECONDS)
    while True:
        try:
            for result in await asyncio.to_thread(run_due):
                for event in result.get("events", []):
                    if event.get("fired"):
                        log.info("standing order %s filed proposal %s",
                                 event["order_id"], event.get("proposal_id"))
        except Exception:
            log.exception("standing-order scheduler failed")
        await asyncio.sleep(
            max(MIN_INTERVAL_SECONDS, STANDING_ORDERS_INTERVAL_SECONDS))


def start() -> asyncio.Task:
    return asyncio.create_task(_loop(), name="standing_orders")


def stop(task: asyncio.Task) -> None:
    task.cancel()


def _fire(db: Session, owner_id: int, row: StandingOrder, side: str,
          price: float, wallet_address: str) -> dict:
    try:
        if side == "buy":
            result = trading.trade(db, owner_id, "buy", row.asset_address,
                                   wallet_address=wallet_address,
                                   notional_usd=float(row.notional_usd),
                                   book=row.book)
        else:
            result = trading.trade(db, owner_id, "sell", row.asset_address,
                                   wallet_address=wallet_address,
                                   quantity=float(row.quantity), book=row.book)
    except trading.TradeError as e:
        return {"fired": False, "reason": f"trade refused: {e}"}
    row.last_proposal_id = result["proposal_id"]
    db.add(AuditLog(owner_id=owner_id, actor="standing_orders",
                    action="standing_order.fired",
                    payload={"id": row.id, "proposal_id": result["proposal_id"],
                             "price": price, "side": side}))
    db.commit()
    return {"fired": True, "proposal_id": result["proposal_id"],
            "swaps": result["swaps"]}


def _as_dict(row: StandingOrder) -> dict:
    return {
        "id": row.id, "kind": row.kind, "symbol": row.symbol,
        "asset_address": row.asset_address, "book": row.book,
        "trigger_price": None if row.trigger_price is None else float(row.trigger_price),
        "notional_usd": None if row.notional_usd is None else float(row.notional_usd),
        "quantity": None if row.quantity is None else float(row.quantity),
        "interval_days": row.interval_days, "status": row.status,
        "next_run_at": row.next_run_at, "last_run_at": row.last_run_at,
        "last_proposal_id": row.last_proposal_id,
    }
