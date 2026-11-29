"""Buy, sell and rebalance on the user's own wallet: sizing, exact swap legs,
recording what the wallet reported, and isolation between wallets."""

from unittest import mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app import auth
from app.db import SessionLocal
from app.main import app
from app.models import (ApiKey, Asset, AuditLog, ExecutionLeg, Holding,
                        ProposalRow, WalletAccount)

WALLET_A = "0x33333333333333333333333333333333333333a3"
WALLET_B = "0x44444444444444444444444444444444444444b4"
USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
H_A = {"X-Wallet-Address": WALLET_A}
H_B = {"X-Wallet-Address": WALLET_B}
TX = "0x" + "ab" * 32


def _nvda() -> str:
    with SessionLocal() as db:
        return db.scalars(select(Asset).where(Asset.symbol == "NVDAc")).first().contract_address


@pytest.fixture
def client():
    """A client with the on-chain sync stubbed out; both wallets cleaned after."""
    auth.reset_rate_limits()
    with SessionLocal() as db:
        owners = [r.id for r in db.query(ApiKey)
                  .filter(ApiKey.wallet_address.in_([WALLET_A, WALLET_B])).all()]
        _drop(db, owners)
    client = TestClient(app)
    me_a = client.get("/api/keys/me", headers=H_A).json()
    me_b = client.get("/api/keys/me", headers=H_B).json()
    assert me_a["owner_id"] != me_b["owner_id"]
    with mock.patch("app.trading.try_sync",
                    return_value={"status": "skipped", "reason": "test"}):
        yield client, me_a["owner_id"], me_b["owner_id"]
    with SessionLocal() as db:
        _drop(db, [me_a["owner_id"], me_b["owner_id"]])


def _drop(db, owners):
    if not owners:
        return
    pids = [r.id for r in db.query(ProposalRow).filter(ProposalRow.owner_id.in_(owners))]
    if pids:
        db.execute(delete(ExecutionLeg).where(ExecutionLeg.proposal_id.in_(pids)))
    db.execute(delete(ProposalRow).where(ProposalRow.owner_id.in_(owners)))
    db.execute(delete(Holding).where(Holding.owner_id.in_(owners)))
    db.execute(delete(WalletAccount).where(WalletAccount.owner_id.in_(owners)))
    db.execute(delete(AuditLog).where(AuditLog.owner_id.in_(owners)))
    db.execute(delete(ApiKey).where(ApiKey.id.in_(owners)))
    db.commit()


def _sync_wallet_balances(owner_id: int, cash: float, nvda: float):
    with SessionLocal() as db:
        db.add(Holding(owner_id=owner_id, book="cash", asset_address=None,
                       quantity=cash, label="wallet"))
        if nvda:
            db.add(Holding(owner_id=owner_id, book="strategic",
                           asset_address=_nvda(), quantity=nvda, label="wallet"))
        db.commit()


def test_buy_sizes_from_price_and_prepares_exact_usdc_swap(client):
    c, owner_a, _ = client
    r = c.post("/api/wallet/trade",
               json={"side": "buy", "symbol": "nvdac", "notional_usd": 100},
               headers=H_A)
    assert r.status_code == 201, r.text
    body = r.json()
    order = body["order"]
    assert order["symbol"] == "NVDAc" and order["notional_usd"] == 100.0
    assert order["quantity"] == round(100 / order["reference_price"], 10)
    assert body["status"] == "pending"
    assert body["balance_sync"]["status"] == "skipped"

    sw = body["swaps"][0]
    assert sw["from_token"] == USDC
    assert sw["to_token"].lower() == _nvda().lower()
    assert sw["from_amount"] == str(100 * 10 ** 6)  # money in, exact
    assert sw["network"] == "base" and sw["status"] == "pending"
    assert sw["wallet_address"] == WALLET_A

    # the trade only files a plan: the book is untouched until the chain moves
    assert c.get("/api/portfolio", headers=H_A).status_code == 404
    with SessionLocal() as db:
        leg = db.get(ExecutionLeg, body["swaps"][0]["leg_id"])
        assert leg.status == "pending" and leg.proposal_id == body["proposal_id"]


def test_sell_checks_synced_balance_and_spends_tokens(client):
    c, owner_a, _ = client
    _sync_wallet_balances(owner_a, cash=250.0, nvda=2.0)

    over = c.post("/api/wallet/trade",
                  json={"side": "sell", "symbol": "NVDAc", "quantity": 5},
                  headers=H_A)
    assert over.status_code == 400
    assert "refusing to sell" in over.json()["detail"]

    broke = c.post("/api/wallet/trade",
                   json={"side": "buy", "symbol": "NVDAc", "notional_usd": 500},
                   headers=H_A)
    assert broke.status_code == 400 and "USDC" in broke.json()["detail"]

    ok = c.post("/api/wallet/trade",
                json={"side": "sell", "symbol": _nvda(), "quantity": 1.5},
                headers=H_A)
    assert ok.status_code == 201, ok.text
    sw = ok.json()["swaps"][0]
    assert sw["from_token"].lower() == _nvda().lower() and sw["to_token"] == USDC
    assert sw["from_amount"] == str(int(round(1.5 * 10 ** 8)))  # NVDAc: 8 decimals


def test_unsized_or_unknown_trade_is_refused(client):
    c, _, _ = client
    for body, code in [
        ({"side": "buy", "symbol": "NVDAc"}, 400),
        ({"side": "buy", "symbol": "NVDAc", "notional_usd": 100, "quantity": 1}, 400),
        ({"side": "buy", "symbol": "NVDAc", "notional_usd": 0.5}, 400),
        ({"side": "buy", "symbol": "ZZZZc", "notional_usd": 100}, 400),
        ({"side": "hold", "symbol": "NVDAc", "notional_usd": 100}, 422),
    ]:
        assert c.post("/api/wallet/trade", json=body, headers=H_A).status_code == code, body


def test_prepare_is_idempotent_and_record_closes_the_proposal(client):
    c, _, _ = client
    created = c.post("/api/wallet/trade",
                     json={"side": "buy", "symbol": "NVDAc", "notional_usd": 50},
                     headers=H_A).json()
    pid = created["proposal_id"]

    again = c.get(f"/api/proposals/{pid}", headers=H_A).json()
    first = c.post(f"/api/proposals/{pid}/execution/prepare", headers=H_A)
    second = c.post(f"/api/proposals/{pid}/execution/prepare", headers=H_A)
    assert first.status_code == 200
    assert [s["leg_id"] for s in first.json()["swaps"]] == \
           [s["leg_id"] for s in second.json()["swaps"]]
    assert again["status"] == "pending"

    # another wallet cannot see or touch the proposal
    assert c.post(f"/api/proposals/{pid}/execution/prepare", headers=H_B).status_code == 404
    assert c.post(f"/api/proposals/{pid}/execution/record",
                  json={"results": [{"leg_id": first.json()["swaps"][0]["leg_id"],
                                     "status": "confirmed"}]},
                  headers=H_B).status_code == 404

    bad_hash = c.post(f"/api/proposals/{pid}/execution/record",
                      json={"results": [{"leg_id": first.json()["swaps"][0]["leg_id"],
                                         "status": "confirmed", "tx_hash": "0x1234"}]},
                      headers=H_A)
    assert bad_hash.status_code == 400

    done = c.post(f"/api/proposals/{pid}/execution/record",
                  json={"results": [{"leg_id": first.json()["swaps"][0]["leg_id"],
                                     "status": "confirmed", "tx_hash": TX}]},
                  headers=H_A)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "executed"
    assert done.json()["legs"][0]["tx_hash"] == TX
    with SessionLocal() as db:
        r = db.get(ProposalRow, pid)
        assert r.status == "executed" and r.decided_at is not None
        assert db.scalars(select(AuditLog).where(
            AuditLog.action == "execution.recorded")).all()


def test_failed_leg_marks_the_proposal_failed(client):
    c, _, _ = client
    created = c.post("/api/wallet/trade",
                     json={"side": "buy", "symbol": "NVDAc", "notional_usd": 20},
                     headers=H_A).json()
    pid, leg_id = created["proposal_id"], created["swaps"][0]["leg_id"]
    out = c.post(f"/api/proposals/{pid}/execution/record",
                 json={"results": [{"leg_id": leg_id, "status": "failed",
                                    "tx_hash": None}]}, headers=H_A)
    assert out.status_code == 200
    assert out.json()["status"] == "execution_failed"


def test_rebalance_files_a_plan_from_drift(client):
    c, owner_a, _ = client
    # a real wallet: one stock far above its target, some USDC alongside
    _sync_wallet_balances(owner_a, cash=50.0, nvda=5.0)
    r = c.post("/api/wallet/rebalance", json={}, headers=H_A)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["action"] == "proposal.created", body
    assert body["status"] == "pending" and body["proposal_id"]
    assert body["swaps"], body
    sides = [s["side"] for s in body["swaps"]]
    assert sides == sorted(sides, key=lambda s: 0 if s == "sell" else 1)  # sells first
    with SessionLocal() as db:
        legs = db.query(ExecutionLeg).filter_by(proposal_id=body["proposal_id"]).all()
        buys = [l for l in legs if l.side == "buy"]
        assert buys and all(l.from_token == USDC for l in buys)
        assert any(l.side == "sell" for l in legs)
        assert all(l.notional_usd_estimate > 0 for l in legs)
    # the plan came from drift, not from the model
    assert body["drift"] and any(row["drifted"] for row in body["drift"])


def test_rebalance_funds_an_empty_policy_book_from_cash(client):
    c, owner_a, _ = client
    # a wallet that holds only USDC: the policy sleeves are empty, but the cash
    # book funds them, so the pass must plan buys instead of reporting "done".
    _sync_wallet_balances(owner_a, cash=1000.0, nvda=0.0)
    r = c.post("/api/wallet/rebalance", json={}, headers=H_A)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["action"] == "proposal.created", body
    assert body["swaps"], body
    assert {s["side"] for s in body["swaps"]} == {"buy"}
    assert all(s["from_token"] == USDC for s in body["swaps"])
    spent = sum(s["notional_usd_estimate"] for s in body["swaps"])
    assert 0 < spent <= 1000.0 + 1e-6  # never plan to spend cash we do not have
    with SessionLocal() as db:
        legs = db.query(ExecutionLeg).filter_by(proposal_id=body["proposal_id"]).all()
        assert legs and all(l.side == "buy" and l.to_token for l in legs)


def test_mcp_exposes_buy_sell_and_rebalance_tools():
    import asyncio
    from app.mcp_server import mcp
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {"buy_stock", "sell_stock", "prepare_swaps",
            "record_execution", "rebalance"} <= names
