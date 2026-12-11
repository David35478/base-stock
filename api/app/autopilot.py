"""Autopilot: the agent team monitors connected wallets on a schedule.

Each scan: re-read on-chain balances for one owner's wallet, check drift
against targets, and when drift exceeds the band, run fresh research on the
largest drifted holding and file a rebalance proposal. Approval stays a human
step unless the owner registered their own agent wallet, in which case the
proposal signs and sends itself with that key (`execution.auto_execute`).

One deployment serves many owners; every scan is scoped to the wallet's owner
so one person's autopilot never touches another person's book.
"""

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from . import (agent_wallet, allocation, execution, notify, policy, portfolio,
               standing_orders, trading, wallet)
from .agents import graph as research_graph
from .db import SessionLocal
from .models import Asset, AuditLog, ProposalRow, WalletAccount

log = logging.getLogger(__name__)
MIN_INTERVAL_MINUTES = 5
FIRST_SCAN_DELAY_SECONDS = 15


def scan_once(db: Session, owner_id: int = 0) -> dict:
    """One monitoring pass for one owner. Returns what it did, safe to call from tests."""
    acct = (db.query(WalletAccount)
              .filter_by(autopilot=True, verified=True, owner_id=owner_id)
              .first())
    if acct is None:
        return {"skipped": "autopilot off or wallet not verified"}

    try:
        result = wallet.sync_wallet_holdings(db, acct.address, owner_id=owner_id)
    except Exception as e:  # RPC down: record, never invent balances
        db.rollback()
        db.add(AuditLog(owner_id=owner_id, actor="autopilot", action="wallet.sync_failed",
                        payload={"address": acct.address, "error": str(e)[:200]}))
        db.commit()
        return {"error": f"balance sync failed: {e}"}

    acct.last_scan_at = wallet.utcnow()
    pending = db.query(ProposalRow).filter_by(status="pending", owner_id=owner_id).count()
    if pending:
        db.add(AuditLog(owner_id=owner_id, actor="autopilot", action="scan.no_action",
                        payload={"reason": "pending proposal awaiting human approval"}))
        db.commit()
        return {"synced": result, "action": "none: pending proposal awaiting approval"}

    positions = portfolio.load_positions(db, owner_id=owner_id)
    targets = policy.targets(db, owner_id)
    band = policy.band(db, owner_id)
    drift_rows = allocation.drift(positions, targets=targets, band=band)
    drifted = [r for r in drift_rows if r.get("drifted")]
    if not drifted:
        db.add(AuditLog(owner_id=owner_id, actor="autopilot", action="scan.no_action",
                        payload={"reason": "allocation within band"}))
        db.commit()
        notify.notify(db, owner_id, "drift.none", {"symbols": []})
        return {"synced": result, "action": "none: within band"}

    notify.notify(db, owner_id, "drift.breach", {
        "symbols": [r.get("symbol") for r in drifted],
        "worst_gap": max(abs(r.get("gap") or 0.0) for r in drifted)})

    limits = policy.risk(db, owner_id)
    plan = allocation.plan(positions, portfolio.universe_rows(),
                           targets=targets, band=band)
    orders, trimmed = trading.cap_orders(plan.get("orders", []), limits["max_order_usd"])
    if trimmed:
        plan = {**plan, "orders": orders, "trimmed": trimmed}
    if orders:
        big = max(drifted, key=lambda r: abs(r.get("gap") or 0.0))
        sym = big.get("symbol")
        addr = None
        if sym and sym != "USDC":
            asset = db.query(Asset).filter_by(symbol=sym).one_or_none()
            addr = asset.contract_address if asset else None
        if addr:
            try:  # spec: research relevant holdings again before proposing
                research_graph.start_run(db, addr)
            except Exception as e:
                log.warning("autopilot research for %s failed: %s", sym, e)
        row = ProposalRow(owner_id=owner_id,
                          drift_payload={"rows": drift_rows, "trigger": "autopilot_drift"},
                          plan_payload=plan, status="pending")
        db.add(row)
        db.flush()
        db.add(AuditLog(owner_id=owner_id, actor="autopilot", action="proposal.created", payload={
            "proposal_id": row.id, "orders": len(plan["orders"]),
            "drifted_symbols": [r.get("symbol") for r in drifted],
            "note": "executes automatically when an agent wallet is registered"}))
        db.commit()
        auto = None
        if agent_wallet.enabled_for(db, owner_id) is not None:
            try:
                trading.prepare(db, row, acct.address)
            except trading.TradeError as e:
                log.warning("autopilot proposal %s cannot be sized: %s", row.id, e)
            auto = execution.auto_execute(db, row)
        out = {"synced": result, "action": "proposal.created", "proposal_id": row.id,
               "orders": len(plan["orders"])}
        if auto is not None:
            out["auto_execution"] = auto
        return out
    db.add(AuditLog(owner_id=owner_id, actor="autopilot", action="scan.no_action",
                    payload={"reason": "drift beyond band but planner produced no orders"}))
    db.commit()
    return {"synced": result, "action": "none: no plannable orders"}


def _due(acct: WalletAccount, now: datetime) -> bool:
    if acct.last_scan_at is None:
        return True
    last = acct.last_scan_at
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return (now - last).total_seconds() >= max(MIN_INTERVAL_MINUTES, acct.interval_minutes) * 60


async def _loop() -> None:
    await asyncio.sleep(FIRST_SCAN_DELAY_SECONDS)
    while True:
        interval = 60
        try:
            now = datetime.now(timezone.utc)
            with SessionLocal() as db:
                accounts = (db.query(WalletAccount)
                              .filter_by(autopilot=True, verified=True).all())
                due = [a.owner_id for a in accounts if _due(a, now)]
                intervals = [max(MIN_INTERVAL_MINUTES, a.interval_minutes) for a in accounts]
                if intervals:
                    interval = min(intervals)
            for owner_id in due:
                with SessionLocal() as db:
                    scan_once(db, owner_id)
        except Exception:
            log.exception("autopilot scan failed")
            interval = MIN_INTERVAL_MINUTES
        await asyncio.sleep(interval * 60)


def start() -> asyncio.Task:
    return asyncio.create_task(_loop(), name="autopilot")


def stop(task: asyncio.Task) -> None:
    task.cancel()
