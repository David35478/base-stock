import pytest
from fastapi.testclient import TestClient

from app import calc
from app.db import Base, SessionLocal, engine
from app.main import app


@pytest.fixture(scope="module", autouse=True)
def _tables():
    Base.metadata.create_all(engine)
    yield


@pytest.fixture()
def client():
    # No identity means no book any more: every REST test acts as one wallet.
    return TestClient(app, headers={"X-Wallet-Address": "0x" + "a1" * 20})


# --- deterministic calc (never the LLM's job) ---

def test_position_value_cash_is_quantity():
    p = calc.Position(book="cash", asset_address=None, symbol="USDC", quantity=100.0,
                      reference_price=1.0)
    assert calc.position_value(p) == 100.0


def test_position_value_unpriced_is_none_not_zero():
    p = calc.Position(book="strategic", asset_address="0x1", symbol="XYZ", quantity=5.0,
                      reference_price=None)
    assert calc.position_value(p) is None


def test_portfolio_summary_weights_sum_to_one():
    positions = [
        calc.Position("strategic", "0xa", "A", 10.0, 100.0),  # 1000
        calc.Position("tactical", "0xb", "B", 4.0, 50.0),     # 200
        calc.Position("cash", None, "USDC", 800.0, 1.0),      # 800
    ]
    s = calc.portfolio_summary(positions)
    assert s["total_value_usd"] == pytest.approx(2000.0)
    assert sum(s["weights"].values()) == pytest.approx(1.0)
    assert s["allocation_usd"] == {"strategic": 1000.0, "tactical": 200.0, "cash": 800.0}


def test_portfolio_summary_counts_unpriced_without_fabricating():
    positions = [
        calc.Position("strategic", "0xa", "A", 10.0, 100.0),
        calc.Position("strategic", "0xc", "C", 7.0, None),
    ]
    s = calc.portfolio_summary(positions)
    assert s["unpriced_positions"] == 1
    assert s["total_value_usd"] == pytest.approx(1000.0)
    assert s["weights"]["strategic"] == pytest.approx(1.0)


def test_portfolio_summary_refuses_empty_priced_set():
    with pytest.raises(ValueError):
        calc.portfolio_summary([calc.Position("strategic", "0x1", "X", 1.0, None)])


# --- API against the real local Postgres ---

def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_assets_list_has_source_and_fetched_at(client):
    r = client.get("/api/assets", params={"search": "NVDA"})
    assert r.status_code == 200
    rows = r.json()
    assert rows, "expected seeded assets"
    for row in rows:
        assert row["source"] in ("coinbase_api", "discovery_snapshot")
        assert row["fetched_at"]


def test_portfolio_roundtrip_seeded_book_and_empty_state(client):
    from app import auth
    from app.db import SessionLocal
    from tests.support import seed_holding

    assets = client.get("/api/assets", params={"search": "AAPL"}).json()
    addr = assets[0]["contract_address"]
    with SessionLocal() as db:
        owner_id = auth.wallet_owner(db, "0x" + "a1" * 20)
    hid = seed_holding(owner_id, book="tactical", quantity=2.5, asset_address=addr)

    pf = client.get("/api/portfolio").json()
    assert pf["label"] == "SIMULATED"
    assert any(h["id"] == hid for h in pf["holdings"])
    assert abs(sum(pf["weights"].values()) - 1.0) < 1e-6


def test_manual_holdings_are_retired(client):
    """The chain is the source of truth: manual writes are gone, not silently kept."""
    r = client.post("/api/portfolio/holdings",
                    json={"book": "tactical", "asset_address": "0xdead", "quantity": 1})
    assert r.status_code == 410
    assert "wallet/sync" in r.json()["detail"]
    assert client.delete("/api/portfolio/holdings/1").status_code == 410
