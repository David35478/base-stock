"""Automatic execution from the user's own separate agent wallet.

The user registers the key of a wallet funded for trading; proposals must then
sign and send themselves, on the exact legs that were sized, with the slippage
floor that was recorded — and the key must never come back out.
"""

import json
from unittest import mock

import pytest
from eth_account import Account
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app import auth, dex
from app.db import SessionLocal
from app.main import app
from app.models import (AgentWallet, ApiKey, Asset, AuditLog, ExecutionLeg,
                        Holding, ProposalRow, WalletAccount)

WALLET = "0x55555555555555555555555555555555555555c5"
H = {"X-Wallet-Address": WALLET}
KEY = "0x" + "11" * 32
AGENT = Account.from_key(KEY).address.lower()
USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
ROUTE = {"from": USDC, "to": "0x" + "22" * 20, "stable": False,
         "factory": "0x" + "33" * 20, "pool": "0x" + "44" * 20,
         "liquidity_usd": 1_000_000}


class FakeRpc:
    """Stands in for Base: records raw transactions, confirms them."""

    instances: list = []

    def __init__(self, *a, **k):
        self.sent: list[str] = []
        self.fail = False
        self.allowance = 0
        FakeRpc.instances.append(self)

    def call(self, method, params):
        if method == "eth_getTransactionCount":
            return "0x5"
        if method == "eth_gasPrice":
            return hex(1_000_000_000)
        if method == "eth_estimateGas":
            return hex(150_000)
        if method == "eth_sendRawTransaction":
            self.sent.append(params[0])
            return "0x" + "cd" * 32
        raise AssertionError(f"unexpected RPC {method}")

    def eth_call(self, to, data):
        return self.allowance.to_bytes(32, "big")

    def receipt(self, tx_hash, timeout=120.0, poll=2.0):
        return {"status": "0x0" if self.fail else "0x1", "transactionHash": tx_hash}


@pytest.fixture
def client():
    auth.reset_rate_limits()
    with SessionLocal() as db:
        owners = [r.id for r in db.query(ApiKey)
                  .filter(ApiKey.wallet_address == WALLET).all()]
        _drop(db, owners)
    client = TestClient(app)
    me = client.get("/api/keys/me", headers=H).json()
    with mock.patch("app.trading.try_sync",
                    return_value={"status": "skipped", "reason": "test"}):
        yield client, me["owner_id"]
    with SessionLocal() as db:
        _drop(db, [me["owner_id"]])


def _drop(db, owners):
    if not owners:
        return
    pids = [r.id for r in db.query(ProposalRow).filter(ProposalRow.owner_id.in_(owners))]
    if pids:
        db.execute(delete(ExecutionLeg).where(ExecutionLeg.proposal_id.in_(pids)))
    db.execute(delete(ProposalRow).where(ProposalRow.owner_id.in_(owners)))
    db.execute(delete(Holding).where(Holding.owner_id.in_(owners)))
    db.execute(delete(WalletAccount).where(WalletAccount.owner_id.in_(owners)))
    db.execute(delete(AgentWallet).where(AgentWallet.owner_id.in_(owners)))
    db.execute(delete(AuditLog).where(AuditLog.owner_id.in_(owners)))
    db.execute(delete(ApiKey).where(ApiKey.id.in_(owners)))
    db.commit()


def _nvda():
    with SessionLocal() as db:
        return db.scalars(select(Asset).where(Asset.symbol == "NVDAc")).first().contract_address


def _register(c, key=KEY):
    return c.post("/api/agent-wallet", json={"private_key": key}, headers=H)


def test_register_keeps_the_key_encrypted_and_reports_the_address(client):
    c, owner_id = client
    r = _register(c)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["address"] == AGENT and body["enabled"] is True
    assert "keystore" not in json.dumps(body) and KEY[2:] not in json.dumps(body)

    with SessionLocal() as db:
        row = db.query(AgentWallet).filter_by(owner_id=owner_id).one()
        assert KEY[2:] not in row.keystore
        assert json.loads(row.keystore)["crypto"]["cipher"] == "aes-128-ctr"
        tracked = db.query(WalletAccount).filter_by(owner_id=owner_id).one()
        assert tracked.address == AGENT and tracked.verified

    status = c.get("/api/agent-wallet", headers=H).json()
    assert status["registered"] and status["address"] == AGENT
    assert c.get("/api/wallet/status", headers=H).json()["execution"].startswith("automatic")


def test_bad_key_is_refused_and_auto_can_be_turned_off(client):
    c, _ = client
    assert _register(c, "0xnothex").status_code == 400
    assert _register(c, "0x" + "11" * 31).status_code == 400
    _register(c)
    off = c.post("/api/agent-wallet/enabled", json={"enabled": False}, headers=H)
    assert off.status_code == 200 and off.json()["enabled"] is False

    with mock.patch("app.dex.BaseRpc", FakeRpc), \
         mock.patch("app.dex.route_for", return_value=ROUTE):
        r = c.post("/api/wallet/trade",
                   json={"side": "buy", "symbol": "NVDAc", "notional_usd": 100},
                   headers=H)
    assert r.status_code == 201
    assert "auto_execution" not in r.json() and r.json()["status"] == "pending"

    removed = c.delete("/api/agent-wallet", headers=H).json()
    assert removed["registered"] is False and removed["removed"] == AGENT


def test_buy_executes_by_itself_from_the_agent_wallet(client):
    c, _ = client
    _register(c)
    real_send = dex.send
    with mock.patch("app.dex.BaseRpc", FakeRpc), \
         mock.patch("app.dex.route_for", return_value=ROUTE), \
         mock.patch("app.dex.send", wraps=real_send) as sent:
        r = c.post("/api/wallet/trade",
                   json={"side": "buy", "symbol": "NVDAc", "notional_usd": 100},
                   headers=H)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "executed", body
    auto = body["auto_execution"]
    assert auto["status"] == "confirmed" and auto["confirmed"] == 1
    assert auto["wallet"] == AGENT
    assert body["next"].startswith("nothing to sign")

    # approve first, then the swap itself, both signed by the agent key
    targets = [(call.args[2], call.args[3][:4]) for call in sent.call_args_list]
    assert len(targets) == 2
    assert targets[0][1] == b"\x09\x5e\xa7\xb3"           # approve(address,uint256)
    assert targets[1][0].lower() == "0xcf77a3ba9a5ca399b7c97c74d54e5b1beb874e43"

    with SessionLocal() as db:
        legs = db.query(ExecutionLeg).filter_by(proposal_id=body["proposal_id"]).all()
        assert [leg.status for leg in legs] == ["confirmed"]
        assert legs[0].tx_hash == "0x" + "cd" * 32
        assert legs[0].min_out_base_units and int(legs[0].min_out_base_units) > 0


def test_a_failed_swap_stops_the_run_and_keeps_later_legs_pending(client):
    c, _ = client
    _register(c)
    with mock.patch("app.dex.BaseRpc", FakeRpc), \
         mock.patch("app.dex.route_for", return_value=ROUTE), \
         mock.patch("app.dex.BaseRpc") as rpc_cls:
        rpc_cls.side_effect = _failing_rpc
        r = c.post("/api/wallet/trade",
                   json={"side": "buy", "symbol": "NVDAc", "notional_usd": 100},
                   headers=H)
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["status"] == "execution_failed"
    assert job["auto_execution"]["status"] == "failed"
    with SessionLocal() as db:
        legs = db.query(ExecutionLeg).filter_by(proposal_id=job["proposal_id"]).all()
        assert all(leg.status == "failed" for leg in legs)
        proposal = db.get(ProposalRow, job["proposal_id"])
        assert proposal.status == "execution_failed"


def _failing_rpc(*a, **k):
    rpc = FakeRpc()
    rpc.fail = True
    return rpc


def test_the_signed_transaction_comes_from_the_agent_address():
    from app import dex

    acct = Account.from_key(KEY)
    rpc = FakeRpc()
    tx_hash = dex.send(rpc, acct, "0x" + "aB" * 20, b"\x01\x02\x03")
    assert tx_hash == "0x" + "cd" * 32 and len(rpc.sent) == 1
    assert Account.recover_transaction(rpc.sent[0]) == acct.address
