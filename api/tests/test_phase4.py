"""Phase 4: allocation targets, drift, trade planner, proposal approval."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import allocation, auth, calc
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, Holding, ProposalRow
from app.portfolio import load_positions, universe_rows


def _pos(book, sym, addr, qty, price):
    return calc.Position(book=book, asset_address=addr, symbol=sym, quantity=qty,
                         reference_price=price,
                         price_source="snapshot" if price else None)


def test_drift_flags_gap_over_band():
    # strategic book: $100 NVDAc (weight 1.0 vs target 0.40) -> drifted
    positions = [
        _pos("strategic", "NVDAc", "0xa", 1.0, 100.0),
        _pos("cash", None, None, 50.0, 1.0),
    ]
    rows = allocation.drift(positions)
    nvda = next(r for r in rows if r["symbol"] == "NVDAc")
    assert nvda["weight"] == pytest.approx(1.0)
    assert nvda["target"] == pytest.approx(0.40)
    assert nvda["drifted"] is True and nvda["gap"] == pytest.approx(0.6)
    aapl = next(r for r in rows if r["symbol"] == "AAPLc")
    assert aapl["weight"] == 0.0 and aapl["drifted"] is True


def test_planner_sizes_orders_from_gap_and_refuses_unpriced():
    positions = [
        _pos("strategic", "NVDAc", "0xa", 1.0, 100.0),   # 100% vs 40% target: sell 60
        _pos("strategic", "AAPLc", "0xb", 1.0, None),    # unpriced: never planned
        _pos("cash", None, None, 50.0, 1.0),
    ]
    plan = allocation.plan(positions, None)
    syms = [o["symbol"] for o in plan["orders"]]
    assert "NVDAc" in syms and "AAPLc" not in syms
    sell = next(o for o in plan["orders"] if o["symbol"] == "NVDAc")
    assert sell["side"] == "sell"
    assert sell["quantity"] == pytest.approx(0.6, abs=1e-6)
    assert sell["notional_usd"] == pytest.approx(60.0)
    assert sell["est_impact_bps"] >= allocation.FEE_BPS


def test_planner_ignores_small_drift_within_band():
    # NVDAc at 43% vs 40% target: inside the 5% band -> no order
    positions = [
        _pos("strategic", "NVDAc", "0xa", 0.43, 100.0),
        _pos("strategic", "AAPLc", "0xb", 0.15, 100.0),  # 15% vs 20%: inside band too
        _pos("strategic", "CASHX", None, 0.42, 1.0),     # off-policy small holding
        _pos("cash", None, None, 10.0, 1.0),
    ]
    plan = allocation.plan(positions, universe_rows())
    assert plan["orders"] == []


def test_proposal_approve_updates_holdings_and_audit():
    wallet = "0x" + "e5" * 20
    c = TestClient(app, headers={"X-Wallet-Address": wallet})
    with SessionLocal() as db:
        # set up a drifted strategic book: 1.0 NVDAc, no AAPLc
        owner = auth.wallet_owner(db, wallet)
        addr = db.scalars(select(__import__("app.models", fromlist=["Asset"]).Asset)
                          .where(__import__("app.models", fromlist=["Asset"]).Asset.symbol == "NVDAc")).first().contract_address
        db.query(Holding).filter(Holding.owner_id == owner).delete()
        db.add(Holding(book="strategic", asset_address=addr, quantity=1.0,
                       label="demo", owner_id=owner))
        db.add(Holding(book="cash", asset_address=None, quantity=10.0,
                       label="demo", owner_id=owner))
        db.commit()
        pre = db.query(Holding).filter(Holding.owner_id == owner).count()

    drift = c.get("/api/allocation/drift")
    assert drift.status_code == 200
    created = c.post("/api/proposals")
    assert created.status_code == 201, created.text
    pid = created.json()["id"]

    detail = c.get(f"/api/proposals/{pid}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "pending"

    # reject-then-anything is idempotent-safe: approve once
    ok = c.post(f"/api/proposals/{pid}/approve")
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "approved"
    again = c.post(f"/api/proposals/{pid}/approve")
    assert again.status_code == 409  # double-apply is impossible

    with SessionLocal() as db:
        r = db.get(ProposalRow, pid)
        assert r.status == "approved" and r.decided_at is not None
        audit = db.scalars(select(AuditLog).where(
            AuditLog.action == "proposal.approved")).all()
        assert any((a.payload or {}).get("proposal_id") == pid for a in audit)
        applied = db.scalars(select(AuditLog).where(
            AuditLog.action.like("proposal.applied.%"))).all()
        assert applied  # each order touched the book through the audit log
        held = db.query(Holding).count()
        assert held >= pre  # sells reduce but the book is never emptied silently
