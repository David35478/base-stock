"""Per-user policy, risk limits, price freshness, slippage, notifications,
cost basis and standing orders — the trading-safety surface."""

from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app import allocation, auth, standing_orders, trading
from app.db import SessionLocal
from app.main import app
from app.models import (ApiKey, Asset, AuditLog, CostBasis, ExecutionLeg,
                        Holding, OwnerPolicy, ProposalRow, StandingOrder,
                        WalletAccount)

WALLET_A = "0x55555555555555555555555555555555555555a5"
WALLET_B = "0x66666666666666666666666666666666666666b6"
H_A = {"X-Wallet-Address": WALLET_A}
H_B = {"X-Wallet-Address": WALLET_B}
TX = "0x" + "cd" * 32


def _nvda() -> str:
    with SessionLocal() as db:
        return db.scalars(select(Asset).where(Asset.symbol == "NVDAc")).first().contract_address


def _drop(db, owners):
    if not owners:
        return
    pids = [r.id for r in db.query(ProposalRow).filter(ProposalRow.owner_id.in_(owners))]
    if pids:
        db.execute(delete(ExecutionLeg).where(ExecutionLeg.proposal_id.in_(pids)))
    for model in (ProposalRow, Holding, WalletAccount, AuditLog, CostBasis,
                  OwnerPolicy, StandingOrder):
        db.execute(delete(model).where(model.owner_id.in_(owners)))
    db.execute(delete(ApiKey).where(ApiKey.id.in_(owners)))
    db.commit()


@pytest.fixture
def client():
    auth.reset_rate_limits()
    with SessionLocal() as db:
        owners = [r.id for r in db.query(ApiKey)
                  .filter(ApiKey.wallet_address.in_([WALLET_A, WALLET_B])).all()]
        _drop(db, owners)
    c = TestClient(app)
    me_a = c.get("/api/keys/me", headers=H_A).json()
    me_b = c.get("/api/keys/me", headers=H_B).json()
    with mock.patch("app.trading.try_sync",
                    return_value={"status": "skipped", "reason": "test"}):
        yield c, me_a["owner_id"], me_b["owner_id"]
    with SessionLocal() as db:
        _drop(db, [me_a["owner_id"], me_b["owner_id"]])


def _fund(owner_id: int, cash: float = 5_000.0, nvda: float = 0.0):
    with SessionLocal() as db:
        db.add(Holding(owner_id=owner_id, book="cash", quantity=cash, label="wallet"))
        if nvda:
            db.add(Holding(owner_id=owner_id, book="strategic",
                           asset_address=_nvda(), quantity=nvda, label="wallet"))
        db.commit()


def _price() -> float:
    from app import trading
    with SessionLocal() as db:
        return trading.resolve(db, "NVDAc", allow_stale=True)["price"]


# --- policy ---------------------------------------------------------------

def test_policy_defaults_when_nothing_was_written(client):
    c, _, _ = client
    body = c.get("/api/policy", headers=H_A).json()
    assert body["targets"] == allocation.TARGETS
    assert body["band"] == allocation.BAND
    assert body["risk"]["max_order_usd"] > 0
    assert body["notify_url"] is None


def test_targets_roundtrip_drive_drift_and_are_per_user(client):
    c, owner_a, owner_b = client
    _fund(owner_a, cash=1_000)
    _fund(owner_b, cash=1_000)
    new = {"strategic": {"AAPLc": 0.5}, "tactical": {}, "cash": {}}
    r = c.put("/api/policy/targets", json={"targets": new, "band": 0.02}, headers=H_A)
    assert r.status_code == 200, r.text
    assert r.json()["targets"] == new and r.json()["band"] == 0.02

    drift = c.get("/api/allocation/drift", headers=H_A).json()
    assert drift["targets"] == new and drift["band"] == 0.02
    # the other wallet is untouched
    assert c.get("/api/policy", headers=H_B).json()["targets"] == allocation.TARGETS


@pytest.mark.parametrize("targets", [
    {"strategic": {"NVDAc": 1.5}},
    {"yolo": {"NVDAc": 0.2}},
    {"cash": {"USDC": 0.2}},
    {"strategic": {"NVDAc": 0.7, "AAPLc": 0.7}},
])
def test_bad_targets_are_rejected(client, targets):
    c, _, _ = client
    r = c.put("/api/policy/targets", json={"targets": targets}, headers=H_A)
    assert r.status_code == 400


# --- risk limits ----------------------------------------------------------

def test_single_order_limit_is_enforced(client):
    c, owner_a, _ = client
    _fund(owner_a)
    assert c.put("/api/policy/risk", json={"risk": {"max_order_usd": 50}},
                 headers=H_A).status_code == 200
    r = c.post("/api/wallet/trade", headers=H_A,
               json={"side": "buy", "symbol": "NVDAc", "notional_usd": 100})
    assert r.status_code == 400
    assert "single-order limit" in r.json()["detail"]


def test_daily_turnover_limit_is_enforced(client):
    c, owner_a, _ = client
    _fund(owner_a)
    c.put("/api/policy/risk", json={"risk": {"max_daily_usd": 150}}, headers=H_A)
    first = c.post("/api/wallet/trade", headers=H_A,
                   json={"side": "buy", "symbol": "NVDAc", "notional_usd": 100})
    assert first.status_code == 201, first.text
    second = c.post("/api/wallet/trade", headers=H_A,
                    json={"side": "buy", "symbol": "NVDAc", "notional_usd": 100})
    assert second.status_code == 400
    assert "daily limit" in second.json()["detail"]


def test_position_cap_is_enforced(client):
    c, owner_a, _ = client
    _fund(owner_a, cash=1_000)
    c.put("/api/policy/risk", json={"risk": {"max_position_pct": 0.6}}, headers=H_A)
    r = c.post("/api/wallet/trade", headers=H_A,
               json={"side": "buy", "symbol": "NVDAc", "notional_usd": 700})
    assert r.status_code == 400
    assert "position cap" in r.json()["detail"]


# --- price freshness and slippage ----------------------------------------

def test_stale_price_is_refused_unless_the_user_opts_in(client):
    c, owner_a, _ = client
    _fund(owner_a)
    with mock.patch("app.trading.MAX_PRICE_AGE_MINUTES", 60), \
         mock.patch("app.portfolio.snapshot_age_minutes", return_value=120.0):
        stale = c.post("/api/wallet/trade", headers=H_A,
                       json={"side": "buy", "symbol": "NVDAc", "notional_usd": 50})
        allowed = c.post("/api/wallet/trade", headers=H_A,
                         json={"side": "buy", "symbol": "NVDAc",
                               "notional_usd": 50, "allow_stale": True})
    assert stale.status_code == 400
    assert "allow_stale" in stale.json()["detail"]
    assert allowed.status_code == 201, allowed.text
    assert allowed.json()["order"]["price_stale"] is True


def test_prepared_swaps_carry_min_out_and_slippage(client):
    c, owner_a, _ = client
    _fund(owner_a)
    body = c.post("/api/wallet/trade", headers=H_A,
                  json={"side": "buy", "symbol": "NVDAc", "notional_usd": 100}).json()
    assert body["swaps"], body
    leg = body["swaps"][0]
    assert leg["slippage_bps"] == 50
    assert int(leg["min_out"]) > 0


# --- notifications --------------------------------------------------------

def test_webhook_fires_on_a_new_proposal(client):
    c, owner_a, _ = client
    _fund(owner_a)
    assert c.put("/api/policy/notify",
                 json={"webhook_url": "https://example.test/hook"},
                 headers=H_A).status_code == 200
    with mock.patch("app.notify.httpx.post") as post:
        post.return_value.raise_for_status.return_value = None
        post.return_value.status_code = 200
        r = c.post("/api/wallet/trade", headers=H_A,
                   json={"side": "buy", "symbol": "NVDAc", "notional_usd": 50})
        assert r.status_code == 201, r.text
        assert post.called
        assert post.call_args.kwargs["json"]["event"] == "proposal.created"


def test_bad_webhook_is_rejected(client):
    c, _, _ = client
    r = c.put("/api/policy/notify", json={"webhook_url": "ftp://nope"}, headers=H_A)
    assert r.status_code == 400


# --- cost basis and P&L ---------------------------------------------------

def test_confirmed_executions_build_cost_basis_and_pnl(client):
    c, owner_a, _ = client
    _fund(owner_a)
    bought = c.post("/api/wallet/trade", headers=H_A,
                    json={"side": "buy", "symbol": "NVDAc", "notional_usd": 100})
    assert bought.status_code == 201, bought.text
    body = bought.json()
    leg_id = body["swaps"][0]["leg_id"]
    rec = c.post(f"/api/proposals/{body['proposal_id']}/execution/record",
                 headers=H_A,
                 json={"results": [{"leg_id": leg_id, "status": "confirmed",
                                    "tx_hash": TX}]})
    assert rec.status_code == 200, rec.text

    perf = c.get("/api/performance", headers=H_A).json()
    position = next(p for p in perf["positions"] if p["symbol"] == "NVDAc")
    assert position["cost_basis_usd"] == pytest.approx(100.0)
    assert position["unrealized_pnl_usd"] == pytest.approx(0.0, abs=1.0)


# --- standing orders ------------------------------------------------------

def test_limit_buy_fires_when_price_is_at_or_below_trigger(client):
    c, owner_a, _ = client
    _fund(owner_a)
    made = c.post("/api/orders", headers=H_A,
                  json={"kind": "limit_buy", "symbol": "NVDAc",
                        "notional_usd": 50, "trigger_price": _price() * 1.1})
    assert made.status_code == 201, made.text
    order_id = made.json()["id"]
    run = c.post("/api/orders/run", headers=H_A).json()
    event = next(e for e in run["events"] if e["order_id"] == order_id)
    assert event["fired"] is True and event["proposal_id"]
    listed = c.get("/api/orders", headers=H_A).json()["orders"]
    assert next(o for o in listed if o["id"] == order_id)["status"] == "filled"


def test_limit_buy_does_not_fire_above_trigger_and_can_be_cancelled(client):
    c, owner_a, _ = client
    _fund(owner_a)
    made = c.post("/api/orders", headers=H_A,
                  json={"kind": "limit_buy", "symbol": "NVDAc",
                        "notional_usd": 50, "trigger_price": _price() * 0.5})
    order_id = made.json()["id"]
    run = c.post("/api/orders/run", headers=H_A).json()
    event = next(e for e in run["events"] if e["order_id"] == order_id)
    assert event["fired"] is False
    assert c.delete(f"/api/orders/{order_id}", headers=H_A).status_code == 200


def test_dca_is_not_due_on_creation_and_rejects_bad_schedules(client):
    c, owner_a, _ = client
    _fund(owner_a)
    made = c.post("/api/orders", headers=H_A,
                  json={"kind": "dca_buy", "symbol": "NVDAc",
                        "notional_usd": 25, "interval_days": 7})
    assert made.status_code == 201, made.text
    run = c.post("/api/orders/run", headers=H_A).json()
    event = next(e for e in run["events"] if e["order_id"] == made.json()["id"])
    assert event["fired"] is False and "not due" in event["reason"]
    bad = c.post("/api/orders", headers=H_A,
                 json={"kind": "dca_buy", "symbol": "NVDAc", "notional_usd": 25})
    assert bad.status_code == 400


def test_scheduler_runs_due_dca_itself_and_leaves_limit_orders_manual(client):
    c, owner_a, _ = client
    _fund(owner_a)
    dca = c.post("/api/orders", headers=H_A,
                 json={"kind": "dca_buy", "symbol": "NVDAc",
                       "notional_usd": 25, "interval_days": 7})
    assert dca.status_code == 201, dca.text
    dca_id = dca.json()["id"]
    limit = c.post("/api/orders", headers=H_A,
                   json={"kind": "limit_buy", "symbol": "NVDAc",
                         "notional_usd": 10, "trigger_price": _price() * 1.1})
    assert limit.status_code == 201, limit.text
    limit_id = limit.json()["id"]
    with SessionLocal() as db:
        row = db.get(StandingOrder, dca_id)
        row.next_run_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

    first = standing_orders.run_due()
    events = [e for r in first for e in r["events"] if e["order_id"] == dca_id]
    assert events and events[0]["fired"] is True and events[0]["proposal_id"]

    # The same slot never fires twice, and the next pass finds nothing due.
    second = standing_orders.run_due()
    assert not [e for r in second for e in r["events"]
                if e["order_id"] == dca_id and e["fired"]]

    listed = {o["id"]: o for o in c.get("/api/orders", headers=H_A).json()["orders"]}
    assert listed[dca_id]["status"] == "active"
    assert listed[limit_id]["status"] == "active"


def test_refused_trade_keeps_the_dca_slot_and_the_limit_order_active(client):
    c, owner_a, _ = client
    _fund(owner_a)
    dca = c.post("/api/orders", headers=H_A,
                 json={"kind": "dca_buy", "symbol": "NVDAc",
                       "notional_usd": 25, "interval_days": 7}).json()
    limit = c.post("/api/orders", headers=H_A,
                   json={"kind": "limit_buy", "symbol": "NVDAc",
                         "notional_usd": 10, "trigger_price": _price() * 1.1}).json()
    due = datetime.now(timezone.utc) - timedelta(minutes=1)
    with SessionLocal() as db:
        db.get(StandingOrder, dca["id"]).next_run_at = due
        db.commit()
    with mock.patch("app.standing_orders.trading.trade",
                    side_effect=trading.TradeError("wallet unreachable")):
        with SessionLocal() as db:
            out = standing_orders.evaluate(db, owner_a, WALLET_A)
    events = {e["order_id"]: e for e in out["events"]}
    assert events[dca["id"]]["fired"] is False
    assert "wallet unreachable" in events[dca["id"]]["reason"]
    assert events[limit["id"]]["fired"] is False
    with SessionLocal() as db:
        row = db.get(StandingOrder, dca["id"])
        assert row.next_run_at == due          # the slot was not spent
        assert db.get(StandingOrder, limit["id"]).status == "active"
