"""Phase 5: history, agent activity stats, reliability health."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import AgentRun, AuditLog, DecisionRow, ProposalRow


def test_history_includes_decisions_proposals_and_audit():
    c = TestClient(app, headers={"X-Wallet-Address": "0x" + "e6" * 20})
    # history is per owner: this wallet needs at least one audit event
    from app import auth
    from app.db import SessionLocal
    from app.models import AuditLog
    with SessionLocal() as db:
        owner_id = auth.wallet_owner(db, "0x" + "e6" * 20)
        db.add(AuditLog(owner_id=owner_id, actor="test", action="test.seed"))
        db.commit()
    r = c.get("/api/history")
    assert r.status_code == 200, r.text
    events = r.json()
    kinds = {e["kind"] for e in events}
    # at least the audit kind exists (seeding/migrations logged actions); the
    # demo DB has decisions and proposals from phases 3-4 live runs
    assert "audit" in kinds
    for e in events:
        assert e["created_at"] is not None
    # newest first
    times = [e["created_at"] for e in events]
    assert times == sorted(times, reverse=True)


def test_agent_activity_stats_shape():
    c = TestClient(app, headers={"X-Wallet-Address": "0x" + "e6" * 20})
    r = c.get("/api/agents/activity")
    assert r.status_code == 200, r.text
    stats = r.json()
    assert stats, "no agent reports in DB; run a research run first"
    for s in stats:
        assert set(s) == {"agent", "reports", "stances", "avg_confidence", "quality"}
        n_stance = sum(s["stances"].values())
        assert n_stance == s["reports"]
        assert 0.0 <= s["avg_confidence"] <= 1.0


def test_health_reports_db_and_runs():
    c = TestClient(app, headers={"X-Wallet-Address": "0x" + "e6" * 20})
    r = c.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database"] is True
    with SessionLocal() as db:
        assert body["agent_runs"] == db.query(AgentRun).count()


def test_history_and_decision_tables_agree():
    c = TestClient(app, headers={"X-Wallet-Address": "0x" + "e6" * 20})
    decisions = c.get("/api/decisions").json()
    history = c.get("/api/history").json()
    hist_dec = [e for e in history if e["kind"] == "cio_decision"]
    # history is capped (default 100) and mixes event kinds, so it can show
    # fewer decisions than the dedicated endpoint; every decision id it does
    # show must exist in the decisions table.
    dec_ids = {d["id"] for d in decisions}
    assert all(e["id"] in dec_ids for e in hist_dec)
    with SessionLocal() as db:
        assert db.query(DecisionRow).count() >= len(decisions)
        assert db.query(ProposalRow).count() >= len([e for e in history if e["kind"] == "rebalance_proposal"])
