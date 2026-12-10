"""Wallet connection (read-only Base tracking) + autopilot scans."""

import json
from unittest import mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app import wallet
from app.db import SessionLocal
from app.main import app
from app.models import Asset, AuditLog, Holding, ProposalRow, WalletAccount

client = TestClient(app, headers={"X-Wallet-Address": "0x" + "ac" * 20})


@pytest.fixture(autouse=True)
def _clean():
    with SessionLocal() as db:
        db.execute(delete(Holding).where(Holding.label == "wallet"))
        db.execute(delete(ProposalRow))
        db.execute(delete(WalletAccount))
        db.execute(delete(AuditLog).where(AuditLog.action.like("wallet.%"),
                                          AuditLog.action.like("autopilot.%"),
                                          AuditLog.action.like("scan.%")))
        db.commit()
    yield
    with SessionLocal() as db:
        db.execute(delete(Holding).where(Holding.label == "wallet"))
        db.execute(delete(WalletAccount))
        db.commit()


ADDRESS = "0x" + "ab" * 20


def _sig(message: str) -> str:
    from eth_account import Account
    from eth_account.messages import encode_defunct
    acct = Account.from_key("0x" + "01" * 32)  # test key, derived address goes to _patch_asset
    return acct.sign_message(encode_defunct(text=message)).signature.hex()


def test_connect_unverified_and_status():
    r = client.post("/api/wallet/connect", json={"address": ADDRESS})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["address"] == ADDRESS
    assert body["verified"] is False
    assert body["autopilot"] is False
    assert body["network"] == "base:8453"
    assert "read-only" in body["execution"]

    s = client.get("/api/wallet/status").json()
    assert s["address"] == ADDRESS and s["verified"] is False


def test_connect_with_bad_signature_stays_unverified():
    r = client.post("/api/wallet/connect", json={
        "address": ADDRESS, "message": "hi", "signature": "0x" + "00" * 65})
    assert r.status_code == 201
    assert r.json()["verified"] is False


def test_connect_rejects_bad_address():
    r = client.post("/api/wallet/connect", json={"address": "0x123"})
    assert r.status_code == 422


def test_sync_requires_wallet():
    assert client.post("/api/wallet/sync").status_code == 404


def test_verify_signature_roundtrip():
    from eth_account import Account
    from eth_account.messages import encode_defunct
    acct = Account.from_key("0x" + "02" * 32)
    sig = acct.sign_message(encode_defunct(text="m")).signature.hex()
    assert wallet.verify_signature("m", "0x" + sig) == acct.address.lower()
    assert wallet.verify_signature("m", "0xdeadbeef") is None


def _seed_asset_and_prices(db):
    """Pick a universe asset that actually has a snapshot price: prices come
    only from the discovery snapshot (keyed by contract address), so an
    arbitrary first asset can be unpriced and drift nothing."""
    from app import portfolio
    rows = [r for r in (portfolio.universe_rows() or []) if r.get("dex_price")]
    assert rows, "discovery snapshot has no priced asset to seed"
    snap = rows[0]
    asset = (db.query(Asset)
               .filter(Asset.contract_address.ilike(snap["address"])).one_or_none())
    if asset is None:
        asset = Asset(symbol=snap["ticker"], name=snap["ticker"],
                      decimals=snap["decimals"], contract_address=snap["address"])
        db.add(asset)
        db.commit()
        db.refresh(asset)
    return asset


def test_autopilot_scan_files_pending_proposal_on_drift():
    from app import autopilot
    from datetime import datetime, timezone
    with SessionLocal() as db:
        asset = _seed_asset_and_prices(db)
        db.add(WalletAccount(address=ADDRESS, verified=True, autopilot=True,
                             interval_minutes=30))
        db.commit()

        balances = {asset.contract_address.lower(): 10.0}
        with mock.patch.object(wallet, "read_balances", return_value=balances):
            result = autopilot.scan_once(db)

    assert "proposal_id" in result.get("action", "") or result.get("action") == "proposal.created", result
    with SessionLocal() as db:
        p = db.query(ProposalRow).filter_by(status="pending").one()
        assert p.plan_payload["orders"]
        acct = db.query(WalletAccount).one()
        assert acct.last_scan_at is not None


def test_autopilot_never_auto_approves():
    from app import autopilot
    with SessionLocal() as db:
        db.add(WalletAccount(address=ADDRESS, verified=True, autopilot=True))
        db.commit()
        with mock.patch.object(wallet, "read_balances",
                               side_effect=RuntimeError("rpc down")):
            result = autopilot.scan_once(db)
    assert "error" in result
    with SessionLocal() as db:
        assert db.query(ProposalRow).count() == 0
        actions = [a.action for a in db.query(AuditLog).filter_by(actor="autopilot")]
        assert "wallet.sync_failed" in actions


def test_autopilot_skips_when_off_or_unverified():
    from app import autopilot
    with SessionLocal() as db:
        db.add(WalletAccount(address=ADDRESS, verified=False, autopilot=True))
        db.commit()
        assert autopilot.scan_once(db) == {"skipped": "autopilot off or wallet not verified"}
        assert db.query(ProposalRow).count() == 0


def test_autopilot_requires_verified_wallet():
    client.post("/api/wallet/connect", json={"address": ADDRESS})
    r = client.post("/api/wallet/autopilot", json={"enabled": True})
    assert r.status_code == 409
