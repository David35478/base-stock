"""Autopilot: the agent team monitors the connected wallet on a schedule.

Each scan: re-read on-chain balances, check drift against targets, and when
drift exceeds the band, run fresh research on the largest drifted holding and
file a *pending* rebalance proposal. It never approves, never executes and
never moves funds — approval stays a human step, per the product spec.
"""

import asyncio
import logging

from sqlalchemy.orm import Session

from . import allocation, portfolio, wallet
from .agents import graph as research_graph
from .db import SessionLocal
from .models import Asset, AuditLog, ProposalRow, WalletAccount

log = logging.getLogger(__name__)
MIN_INTERVAL_MINUTES = 5
FIRST_SCAN_DELAY_SECONDS = 15


def scan_once(db: Session) -> dict:
    """One monitoring pass. Returns what it did, safe to call from tests."""
    acct = db.query(WalletAccount).filter_by(autopilot=True, verified=True).one_or_none()
    if acct is None:
        return {"skipped": "autopilot off or wallet not verified"}

    try:
        result = wallet.sync_wallet_holdings(db, acct.address)
    except Exception as e:  # RPC down: record, never invent balances
        db.rollback()
        db.add(AuditLog(actor="autopilot", action="wallet.sync_failed",
                        payload={"address": acct.address, "error": str(e)[:200]}))
        db.commit()
        return {"error": f"balance sync failed: {e}"}

    acct.last_scan_at = wallet.utcnow()
    pending = db.query(ProposalRow).filter_by(status="pending").count()
    if pending:
        db.add(AuditLog(actor="autopilot", action="scan.no_action",
                        payload={"reason": "pending proposal awaiting human approval"}))
        db.commit()
        return {"synced": result, "action": "none: pending proposal awaiting approval"}

    positions = portfolio.load_positions(db)
    drift_rows = allocation.drift(positions)
    drifted = [r for r in drift_rows if r.get("drifted")]
    if not drifted:
        db.add(AuditLog(actor="autopilot", action="scan.no_action",
                        payload={"reason": "allocation within band"}))
        db.commit()
        return {"synced": result, "action": "none: within band"}

    plan = allocation.plan(positions, portfolio.universe_rows())
    if plan.get("orders"):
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
        row = ProposalRow(drift_payload={"rows": drift_rows, "trigger": "autopilot_drift"},
                          plan_payload=plan, status="pending")
        db.add(row)
        db.flush()
        db.add(AuditLog(actor="autopilot", action="proposal.created", payload={
            "proposal_id": row.id, "orders": len(plan["orders"]),
            "drifted_symbols": [r.get("symbol") for r in drifted],
            "note": "pending; execution requires human approval in the app"}))
        db.commit()
        return {"synced": result, "action": "proposal.created", "proposal_id": row.id,
                "orders": len(plan["orders"])}
    db.add(AuditLog(actor="autopilot", action="scan.no_action",
                    payload={"reason": "drift beyond band but planner produced no orders"}))
    db.commit()
    return {"synced": result, "action": "none: no plannable orders"}


async def _loop() -> None:
    await asyncio.sleep(FIRST_SCAN_DELAY_SECONDS)
    while True:
        try:
            with SessionLocal() as db:
                acct = db.query(WalletAccount).filter_by(autopilot=True, verified=True).one_or_none()
                interval = max(MIN_INTERVAL_MINUTES, acct.interval_minutes if acct else 60)
                scan_once(db)
        except Exception:
            log.exception("autopilot scan failed")
            interval = MIN_INTERVAL_MINUTES
        await asyncio.sleep(interval * 60)


def start() -> asyncio.Task:
    return asyncio.create_task(_loop(), name="autopilot")


def stop(task: asyncio.Task) -> None:
    task.cancel()
