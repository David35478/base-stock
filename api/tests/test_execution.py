"""Wallet MCP execution: swap-leg planning and wallet-mode approval."""

from unittest import mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app import auth, execution
from app.db import SessionLocal
from app.main import app
from app.models import Asset, AuditLog, ExecutionLeg, Holding, ProposalRow, WalletAccount

ADDRESS = "0x" + "ab" * 20
client = TestClient(app, headers={"X-Wallet-Address": ADDRESS})
TOKEN = "0x" + "11" * 20
USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"

DECIMALS = {TOKEN: 18, USDC: 6}


@pytest.fixture(autouse=True)
def _clean():
    def wipe():
        with SessionLocal() as db:
            db.execute(delete(ExecutionLeg))
            db.execute(delete(ProposalRow))
            db.execute(delete(Holding).where(Holding.asset_address == TOKEN))
            db.execute(delete(Asset).where(Asset.contract_address == TOKEN))
            db.execute(delete(WalletAccount))
            db.execute(delete(Holding).where(Holding.label == "wallet"))
            db.execute(delete(AuditLog).where(AuditLog.action.like("proposal.%")))
            db.commit()
    with mock.patch.object(execution, "decimals_for", return_value=DECIMALS):
        wipe()
        yield
    wipe()


def _order(side, qty, symbol="NVDAc", addr=TOKEN):
    return {"book": "strategic", "symbol": symbol, "asset_address": addr,
            "side": side, "quantity": qty, "notional_usd": 100.0,
            "est_impact_bps": 10, "reason": "test"}


def test_swap_legs_sells_first_routed_through_usdc():
    legs = execution.swap_legs(
        [_order("buy", 1), _order("sell", 2)], DECIMALS)
    assert [l["side"] for l in legs] == ["sell", "buy"]  # sells fund the buys
    sell, buy = legs
    assert sell["from_token"] == TOKEN and sell["to_token"] == USDC
    assert sell["from_amount_base_units"] == int(2 * 1e18)
    assert buy["from_token"] == USDC and buy["to_token"] == TOKEN
    assert buy["from_amount_base_units"] == int(1e18)


def test_swap_legs_cash_orders_skipped_unknown_address_refused():
    assert execution.swap_legs(
        [{"book": "cash", "symbol": "USDC", "asset_address": None,
          "side": "buy", "quantity": 1, "notional_usd": 1.0}], DECIMALS) == []
    with pytest.raises(execution.ExecutionError):
        execution.swap_legs([_order("buy", 1, addr="0x" + "99" * 20)], DECIMALS)


def _verified_wallet():
    from eth_account import Account
    from eth_account.messages import encode_defunct
    acct = Account.from_key("0x" + "01" * 32)
    msg = "test"
    sig = acct.sign_message(encode_defunct(text=msg)).signature.hex()
    r = client.post("/api/wallet/connect",
                    json={"address": acct.address, "message": msg,
                          "signature": "0x" + sig})
    assert r.json()["verified"] is True
    return acct.address


def _proposal(db, orders):
    owner = auth.wallet_owner(db, ADDRESS)
    p = ProposalRow(owner_id=owner, drift_payload={},
                    plan_payload={"orders": orders}, status="pending")
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def test_wallet_mode_requires_verified_wallet():
    with SessionLocal() as db:
        p = _proposal(db, [])
    r = client.post(f"/api/proposals/{p.id}/approve", json={"mode": "wallet"})
    assert r.status_code == 409, r.text
    with SessionLocal() as db:
        assert db.get(ProposalRow, p.id).status == "pending"


def test_wallet_mode_without_mcp_config_is_503_and_stays_pending():
    address = _verified_wallet()
    assert execution.configured() is False  # WALLET_MCP_URL unset in tests
    with SessionLocal() as db:
        p = _proposal(db, [_order("sell", 1)])
    r = client.post(f"/api/proposals/{p.id}/approve", json={"mode": "wallet"})
    assert r.status_code == 503, r.text
    with SessionLocal() as db:
        assert db.get(ProposalRow, p.id).status == "pending"


class _FakeMCP:
    """Stands in for WalletMCPClient: records swap calls, scripted results."""

    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def swap(self, wallet_address, from_token, to_token, from_amount):
        self.calls.append((from_token, to_token, from_amount))
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _result(text):
    return {"content": [{"type": "text", "text": text}]}


def test_execute_proposal_confirms_legs_and_audits():
    with SessionLocal() as db:
        db.add(WalletAccount(address=ADDRESS, verified=True,
                             owner_id=auth.wallet_owner(db, ADDRESS)))
        p = _proposal(db, [_order("sell", 2), _order("buy", 1)])
        fake = _FakeMCP([
            _result("swapped, tx: 0x" + "cd" * 32 + " ok"),
            _result("swapped"),
        ])
        result = execution.execute_proposal(db, p, ADDRESS, client=fake)
    assert result["status"] == "confirmed" and result["confirmed"] == 2
    assert fake.calls[0] == (TOKEN, USDC, 2 * 10 ** 18)
    assert fake.calls[1] == (USDC, TOKEN, 10 ** 18)
    with SessionLocal() as db:
        legs = db.query(ExecutionLeg).order_by(ExecutionLeg.id).all()
        assert [l.status for l in legs] == ["confirmed", "confirmed"]
        assert legs[0].tx_hash == "0x" + "cd" * 32
        assert db.get(ProposalRow, p.id).status == "pending"  # endpoint sets status, not the engine


def test_execute_proposal_failure_stops_and_keeps_pending_legs():
    with SessionLocal() as db:
        db.add(WalletAccount(address=ADDRESS, verified=True,
                             owner_id=auth.wallet_owner(db, ADDRESS)))
        p = _proposal(db, [_order("sell", 2), _order("buy", 1)])
        fake = _FakeMCP([RuntimeError("insufficient allowance")])
        result = execution.execute_proposal(db, p, ADDRESS, client=fake)
    assert result["status"] == "failed"
    assert len(fake.calls) == 1  # the buy never ran
    with SessionLocal() as db:
        legs = db.query(ExecutionLeg).order_by(ExecutionLeg.id).all()
        assert [l.status for l in legs] == ["failed", "pending"]
        assert legs[1].raw_response is None


def test_execute_proposal_requires_config_and_verified_wallet():
    with SessionLocal() as db:
        p = _proposal(db, [])
    assert execution.configured() is False  # WALLET_MCP_URL unset in tests
    with SessionLocal() as db, pytest.raises(execution.ExecutionError, match="not configured"):
        execution.execute_proposal(db, p, ADDRESS)
    with SessionLocal() as db:
        db.add(WalletAccount(address=ADDRESS.lower(), verified=False))
        db.commit()
    with SessionLocal() as db, pytest.raises(execution.ExecutionError, match="not configured"):
        execution.execute_proposal(db, p, ADDRESS)


def test_tx_hash_extraction():
    assert execution._tx_hash("txHash: 0x" + "ab" * 32) == "0x" + "ab" * 32
    assert execution._tx_hash("0x1234") is None
    assert execution._tx_hash("no hash here") is None


def test_mcp_server_lists_execution_tools():
    import asyncio
    from app.mcp_server import mcp
    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    assert "get_execution" in names and "approve_proposal" in names
