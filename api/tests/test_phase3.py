"""Phase 3: debate, Risk Manager, CIO decision — all deterministic."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents import agents as agent_mod
from app.agents import graph as research_graph
from app.agents.cio import run_cio
from app.agents.data import load_context
from app.agents.debate import run_debate
from app.agents.risk import run_risk
from app.agents.state import NODES, AgentReport, ResearchState
from app.db import SessionLocal
from app.main import app
from app.models import AgentRun, Asset, AuditLog, DecisionRow
from app.portfolio import load_positions, universe_rows


def _report(agent, stance, confidence=0.8, quality="live"):
    return AgentReport(
        agent=agent, mode="deterministic", stance=stance, confidence=confidence,
        data_quality=quality, summary=f"{agent} summary",
        findings=[f"{agent} finding one", f"{agent} finding two"],
    )


@pytest.fixture(scope="module")
def nvdac_reports():
    with SessionLocal() as db:
        a = db.scalars(select(__import__("app.models", fromlist=["Asset"]).Asset)
                       .where(__import__("app.models", fromlist=["Asset"]).Asset.symbol == "NVDAc")).first()
        assert a is not None, "assets not synced"
        ctx = load_context(db, a.contract_address)
    reports = {}
    for node in NODES[:-1]:
        reports[node] = agent_mod.run_node(node, ctx, reports)
    reports["contrarian"] = agent_mod.run_node("contrarian", ctx, reports)
    return reports


def test_debate_is_deterministic_and_bounded(nvdac_reports):
    d1 = run_debate(nvdac_reports)
    d2 = run_debate(nvdac_reports)
    assert d1.model_dump() == d2.model_dump()
    assert len(d1.rounds) <= 3
    for i, rnd in enumerate(d1.rounds, start=1):
        assert rnd.round == i
    s = d1.scores
    total = s.bull_share + s.bear_share + s.neutral_share
    assert total == pytest.approx(0.0, abs=1e-6) or total == pytest.approx(1.0, abs=1e-6)
    assert d1.outcome in ("bull_favored", "bear_favored", "contested")


def test_debate_challenge_discounts_weak_evidence():
    reports = {
        "weak_bull": _report("technical", "bullish", confidence=0.2, quality="stale"),
        "strong_bear": _report("fundamentals", "bearish", confidence=0.9, quality="live"),
        "mid_bull": _report("liquidity", "bullish", confidence=0.7, quality="live"),
    }
    d = run_debate(reports)
    # the strong bear item is never challenged: only weak evidence gets discounted
    challenged = [t.challenged_agent for r in d.rounds for t in (r.bull, r.bear) if t.challenged_agent]
    assert "strong_bear" not in challenged


def test_risk_manager_blocks_on_fail_and_skips_without_data():
    from app import calc
    positions = [
        calc.Position(book="tactical", asset_address="0xabc", symbol="XX",
                      quantity=1.0, reference_price=100.0, price_source="snapshot"),
        calc.Position(book="cash", asset_address=None, symbol="USDC",
                      quantity=10.0, reference_price=1.0, price_source="static_cash_usd"),
    ]
    risk = run_risk(positions, universe_rows())
    names = {c.name for c in risk.checks}
    assert {"pricing_coverage", "max_single_weight", "cash_buffer"} <= names
    assert risk.overall in ("pass", "warn", "fail")
    assert risk.blocked == any(c.status == "fail" for c in risk.checks)

    empty = run_risk([], universe_rows())
    assert all(c.status == "skip" for c in empty.checks)
    assert not empty.blocked


def test_cio_respects_risk_block_and_scores_evidence():
    reports = {
        "bullish_a": _report("technical", "bullish", 0.9, "live"),
        "bearish_a": _report("fundamentals", "bearish", 0.9, "live"),
    }
    debate = run_debate(reports)
    from app.agents.state import RiskCheck, RiskReport
    blocked_risk = RiskReport(
        checks=[RiskCheck(name="max_single_weight", status="fail", detail="x",
                          metric=0.9, threshold=0.5)],
        overall="fail", blocked=True, sources=[],
    )
    d = run_cio(reports, debate, blocked_risk)
    assert d.action == "blocked"
    assert d.risk_blockers == ["max_single_weight"]

    clean_risk = RiskReport(checks=[], overall="pass", blocked=False, sources=[])
    d2 = run_cio(reports, debate, clean_risk)
    assert d2.action == "monitor"
    assert d2.verdict in ("bullish", "bearish", "neutral", "no_view")
    assert d2.mode == "deterministic"
    # dissent and rationale never cite an agent that does not exist
    for i in d2.rationale + d2.dissent:
        assert i.agent in reports


def test_full_run_records_decision_and_audit(nvdac_reports):
    c = TestClient(app, headers={"X-Wallet-Address": "0x" + "e3" * 20})
    with SessionLocal() as db:
        from app.models import Asset
        a = db.scalars(select(Asset).where(Asset.symbol == "NVDAc")).first()
        address = a.contract_address
    r = c.post(f"/api/research/runs/{address.lower()}")
    assert r.status_code == 201, r.text
    rid = r.json()["run_id"]

    dec = c.get(f"/api/research/runs/{rid}/decision")
    assert dec.status_code == 200, dec.text
    body = dec.json()
    assert body["mode"] == "deterministic"
    assert body["action"] in ("monitor", "blocked")
    assert -1.0 <= body["score"] <= 1.0

    listing = c.get("/api/decisions")
    assert listing.status_code == 200
    assert any(x["run_id"] == rid for x in listing.json())

    with SessionLocal() as db:
        row = db.get(DecisionRow, body["decision_id"])
        assert row is not None and row.run_id == rid
        audit = db.scalars(select(AuditLog).where(AuditLog.actor == "cio")).all()
        assert any((a.payload or {}).get("run_id") == rid for a in audit)
