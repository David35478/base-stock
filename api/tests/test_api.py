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
    return TestClient(app)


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


def test_portfolio_roundtrip_create_and_delete(client):
    assets = client.get("/api/assets", params={"search": "AAPL"}).json()
    addr = assets[0]["contract_address"]
    r = client.post("/api/portfolio/holdings",
                    json={"book": "tactical", "asset_address": addr, "quantity": 2.5})
    assert r.status_code == 201, r.text
    hid = r.json()["id"]
    assert r.json()["book"] == "tactical"

    pf = client.get("/api/portfolio").json()
    assert pf["label"] == "SIMULATED / DEMO"
    assert any(h["id"] == hid for h in pf["holdings"])
    assert abs(sum(pf["weights"].values()) - 1.0) < 1e-6

    assert client.delete(f"/api/portfolio/holdings/{hid}").status_code == 204
    pf2 = client.get("/api/portfolio")
    if pf2.status_code == 404:
        assert pf2.json()["detail"].startswith("portfolio empty")
    else:
        assert pf2.status_code == 200
        assert not any(h["id"] == hid for h in pf2.json()["holdings"])


def test_add_holding_rejects_unknown_asset_and_bad_book(client):
    assert client.post("/api/portfolio/holdings",
                       json={"book": "tactical", "asset_address": "0xdead", "quantity": 1}).status_code == 400
    assert client.post("/api/portfolio/holdings",
                       json={"book": "yolo", "quantity": 1}).status_code == 422
    assert client.post("/api/portfolio/holdings",
                       json={"book": "cash", "quantity": -5}).status_code == 422
