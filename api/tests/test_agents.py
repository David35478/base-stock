"""Phase 2: agent state machine, six agents, provenance rules."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents import agents as agent_mod
from app.agents import graph as research_graph
from app.agents.data import load_context
from app.agents.state import NODES, AgentReport, ResearchState
from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import AgentRun, Asset
from app.sync import sync_assets


@pytest.fixture(scope="module", autouse=True)
def _tables():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        sync_assets(db)
    yield


@pytest.fixture(scope="module")
def nvdac_address():
    with SessionLocal() as db:
        a = db.scalars(select(Asset).where(Asset.symbol == "NVDAc")).first()
        assert a is not None, "assets not synced; run /api/assets once"
        return a.contract_address


def test_state_roundtrip_validation():
    rep = AgentReport(
        agent="technical", mode="deterministic", stance="neutral", confidence=0.5,
        data_quality="snapshot", summary="s", findings=["f"],
    )
    state = ResearchState(run_id=1, asset_address="0x0", symbol="X", status="running")
    state.reports["technical"] = rep
    state2 = ResearchState.model_validate(state.model_dump(mode="json"))
    assert state2.reports["technical"].agent == "technical"


def test_report_rejects_bad_confidence_and_blank_summary():
    with pytest.raises(Exception):
        AgentReport(agent="technical", mode="deterministic", stance="neutral",
                    confidence=1.5, data_quality="snapshot", summary="s")
    with pytest.raises(Exception):
        AgentReport(agent="technical", mode="deterministic", stance="neutral",
                    confidence=0.5, data_quality="snapshot", summary="  ")


def test_unknown_agent_name_rejected():
    with pytest.raises(Exception):
        AgentReport(agent="hacker", mode="deterministic", stance="neutral",
                    confidence=0.5, data_quality="snapshot", summary="s")


def test_six_agents_all_run_with_sources(nvdac_address):
    with SessionLocal() as db:
        ctx = load_context(db, nvdac_address)
        reports = {}
        for node in NODES[:-1]:
            reports[node] = agent_mod.run_node(node, ctx, reports)
        reports["contrarian"] = agent_mod.run_node("contrarian", ctx, reports)
        assert set(reports) == set(NODES)
        for r in reports.values():
            assert r.summary.strip()
            if r.data_quality != "unavailable":
                assert len(r.sources) >= 1, f"{r.agent} claims data with no source"
                for s in r.sources:
                    assert s.ref.lower() == nvdac_address.lower()
                    assert s.source_system


def test_unavailable_data_never_claims_view():
    with SessionLocal() as db:
        ctx = load_context(db, "0xdoesnotexist")
        assert ctx is None or all(
            ds.quality == "unavailable" for ds in ctx.datasets.values()
        )
        if ctx is not None:
            for name in ("technical", "liquidity", "valuation", "quant_risk"):
                rep = agent_mod.run_node(name, ctx, {})
                assert rep.stance == "no_view"
                assert rep.data_quality == "unavailable"
                assert rep.confidence == 0.0
                assert rep.sources == []


def test_valuation_never_invents_nav(nvdac_address):
    with SessionLocal() as db:
        ctx = load_context(db, nvdac_address)
        rep = agent_mod.run_node("valuation", ctx, {})
        assert rep.metrics.get("nav_premium_pct") is None
        assert rep.stance == "no_view"


def test_run_is_checkpointed_and_resumable(nvdac_address):
    with SessionLocal() as db:
        state = research_graph.start_run(db, nvdac_address)
        assert state.status == "complete"
        assert len(state.completed_nodes) == 6
        row = db.get(AgentRun, state.run_id)
        assert row is not None
        reloaded = ResearchState.model_validate(row.state)
        assert len(reloaded.reports) == 6
        out = research_graph.get_run(db, state.run_id)
        assert out["status"] == "complete"
        assert len(out["reports"]) == 6
        resumed = research_graph.resume_run(db, state.run_id)
        assert resumed.status == "complete"


def test_api_research_endpoints(nvdac_address):
    c = TestClient(app, headers={"X-Wallet-Address": "0x" + "e4" * 20})
    agents = c.get("/api/research/agents")
    assert agents.status_code == 200
    assert {a["name"] for a in agents.json()["agents"]} == set(NODES)
    r = c.post(f"/api/research/runs/{nvdac_address.lower()}")
    assert r.status_code == 201, r.text
    body = r.json()
    assert len(body["reports"]) == 6
    rid = body["run_id"]
    got = c.get(f"/api/research/runs/{rid}")
    assert got.status_code == 200
    assert got.json()["symbol"]
    listing = c.get("/api/research/runs")
    assert listing.status_code == 200
    assert any(x["run_id"] == rid for x in listing.json())
    assert c.post("/api/research/runs/999999/resume").status_code == 404
    assert c.post("/api/research/runs/0xdeadbeef").status_code == 404
