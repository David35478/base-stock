"""Multi-user contract: one personal key = one isolated book, research shared."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app import auth
from app.db import SessionLocal
from app.main import app
from app.models import ApiKey, AuditLog, Holding, ProposalRow, WalletAccount

ADDR = "0x00000000000000000000000000000000000000aa"


@pytest.fixture
def keys():
    """Two personal keys, and everything they create removed afterwards."""
    auth.reset_rate_limits()
    with SessionLocal() as db:
        top = db.query(ApiKey).order_by(ApiKey.id.desc()).first()
    base = top.id if top else 0
    client = TestClient(app)
    a = client.post("/api/keys", json={"label": "alice"}).json()
    b = client.post("/api/keys", json={"label": "bob"}).json()
    yield client, a, b
    with SessionLocal() as db:
        ids = [r.id for r in db.query(ApiKey).filter(ApiKey.id > base).all()]
        if ids:
            db.execute(delete(Holding).where(Holding.owner_id.in_(ids)))
            db.execute(delete(ProposalRow).where(ProposalRow.owner_id.in_(ids)))
            db.execute(delete(WalletAccount).where(WalletAccount.owner_id.in_(ids)))
            db.execute(delete(AuditLog).where(AuditLog.owner_id.in_(ids)))
            db.execute(delete(ApiKey).where(ApiKey.id.in_(ids)))
            db.commit()


def _h(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"}


def test_every_user_gets_a_key_and_its_own_owner(keys):
    client, a, b = keys
    assert a["api_key"].startswith(auth.KEY_NAMESPACE)
    assert a["api_key"] != b["api_key"]
    assert a["owner_id"] != b["owner_id"]
    me = client.get("/api/keys/me", headers=_h(a["api_key"])).json()
    assert me["personal_key"] is True and me["owner_id"] == a["owner_id"]
    assert "api_key" not in me


def test_holdings_are_private_to_each_key(keys):
    client, a, b = keys
    assert client.get("/api/portfolio").status_code in (200, 404)  # shared demo book
    before = len(client.get("/api/portfolio").json().get("holdings", [])) \
        if client.get("/api/portfolio").status_code == 200 else 0

    res = client.post("/api/portfolio/holdings", json={"book": "cash", "quantity": 2500},
                      headers=_h(a["api_key"]))
    assert res.status_code == 201

    alice = client.get("/api/portfolio", headers=_h(a["api_key"]))
    bob = client.get("/api/portfolio", headers=_h(b["api_key"]))
    assert alice.status_code == 200 and alice.json()["holdings"][0]["quantity"] == 2500
    assert bob.status_code == 404  # bob's book is empty, not alice's

    # a personal book never leaks into the shared demo book
    demo = client.get("/api/portfolio")
    assert demo.status_code in (200, 404)
    if demo.status_code == 200:
        assert len(demo.json()["holdings"]) == before


def test_proposals_and_history_are_private(keys):
    client, a, b = keys
    client.post("/api/portfolio/holdings", json={"book": "cash", "quantity": 5000},
                headers=_h(a["api_key"]))
    created = client.post("/api/proposals", headers=_h(a["api_key"]))
    assert created.status_code == 201
    pid = created.json()["id"]

    assert client.get(f"/api/proposals/{pid}", headers=_h(a["api_key"])).status_code == 200
    assert client.get(f"/api/proposals/{pid}", headers=_h(b["api_key"])).status_code == 404
    assert client.post(f"/api/proposals/{pid}/approve",
                       headers=_h(b["api_key"])).status_code == 404
    assert client.get("/api/proposals", headers=_h(b["api_key"])).json() == []

    kinds = {e["kind"] for e in client.get("/api/history", headers=_h(a["api_key"])).json()}
    assert "rebalance_proposal" in kinds
    assert client.get("/api/history", headers=_h(b["api_key"])).json() == [] or all(
        e["kind"] == "cio_decision"
        for e in client.get("/api/history", headers=_h(b["api_key"])).json())


def test_wallets_are_private(keys):
    client, a, b = keys
    res = client.post("/api/wallet/connect", json={"address": ADDR}, headers=_h(a["api_key"]))
    assert res.status_code == 201 and res.json()["address"] == ADDR
    assert client.get("/api/wallet/status", headers=_h(a["api_key"])).json()["address"] == ADDR
    assert client.get("/api/wallet/status", headers=_h(b["api_key"])).json()["address"] is None
    # bob cannot sync alice's wallet: he has none of his own
    assert client.post("/api/wallet/sync", headers=_h(b["api_key"])).status_code == 404


def test_revoked_key_is_rejected(keys):
    client, a, _ = keys
    assert client.delete("/api/keys/me", headers=_h(a["api_key"])).status_code == 204
    assert client.get("/api/portfolio", headers=_h(a["api_key"])).status_code == 401
    assert client.get("/api/keys/me", headers=_h(a["api_key"])).status_code == 401
