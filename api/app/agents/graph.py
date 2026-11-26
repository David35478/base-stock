"""Research graph runner: a checkpointed state machine over the six agents.

Nodes run in order; after each node the full ResearchState is validated and
persisted to agent_runs.state, so an interrupted run can be resumed from its
checkpoint instead of starting over. This is the hand-rolled equivalent of a
LangGraph StateGraph with a checkpointer — same shape: typed state, node
functions, edges in a fixed order, checkpoint after every step.
"""

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import agents as agent_mod
from .cio import run_cio
from .data import load_context
from .debate import run_debate
from .risk import run_risk
from ..models import AgentReportRow, AgentRun, AuditLog, DecisionRow
from ..portfolio import load_positions, universe_rows
from .state import NODES, AgentReport, ResearchState

logger = logging.getLogger(__name__)


def _persist_state(db: Session, run: AgentRun, state: ResearchState) -> None:
    state.updated_at = datetime.now(timezone.utc)
    run.state = state.model_dump(mode="json")
    run.status = state.status
    db.add(run)
    db.commit()


def _persist_report(db: Session, run_id: int, report: AgentReport) -> None:
    db.add(
        AgentReportRow(
            run_id=run_id,
            agent=report.agent,
            stance=report.stance,
            mode=report.mode,
            data_quality=report.data_quality,
            output=report.model_dump(mode="json"),
        )
    )
    db.commit()


def _persist_decision(db: Session, run: AgentRun, state: ResearchState) -> None:
    decision = state.decision
    assert decision is not None
    row = DecisionRow(
        run_id=run.id,
        asset_address=run.asset_address,
        symbol=run.symbol,
        verdict=decision.verdict,
        action=decision.action,
        confidence=decision.confidence,
        score=decision.score,
        payload=decision.model_dump(mode="json"),
    )
    db.add(row)
    db.add(
        AuditLog(
            actor="cio",
            action="decision.recorded",
            payload={
                "run_id": run.id,
                "asset_address": run.asset_address,
                "verdict": decision.verdict,
                "action": decision.action,
                "score": decision.score,
                "risk_blockers": decision.risk_blockers,
            },
        )
    )
    db.commit()
    decision.decision_id = row.id
    decision.created_at = row.created_at


def start_run(db: Session, address: str) -> ResearchState:
    ctx = load_context(db, address)
    if ctx is None:
        raise LookupError(f"asset {address} not found; sync assets first")
    run = AgentRun(asset_address=ctx.address, symbol=ctx.symbol, status="running")
    db.add(run)
    db.commit()
    db.add(
        AuditLog(
            actor="agent_runner",
            action="research_run_started",
            payload={"run_id": run.id, "asset_address": ctx.address},
        )
    )
    db.commit()
    state = ResearchState(run_id=run.id, asset_address=ctx.address, symbol=ctx.symbol,
                          status="running")
    _persist_state(db, run, state)
    return _execute(db, run, ctx, state)


def resume_run(db: Session, run_id: int) -> ResearchState:
    run = db.get(AgentRun, run_id)
    if run is None:
        raise LookupError("run not found")
    state = ResearchState.model_validate(run.state)
    ctx = load_context(db, run.asset_address)
    if ctx is None:
        raise LookupError(f"asset {run.asset_address} not found")
    return _execute(db, run, ctx, state)


def _execute(db: Session, run: AgentRun, ctx, state: ResearchState) -> ResearchState:
    try:
        for node in NODES:
            if node in state.completed_nodes:
                continue
            report = agent_mod.run_node(node, ctx, state.reports)
            state.reports[node] = report
            state.completed_nodes.append(node)
            _persist_state(db, run, state)
            _persist_report(db, run.id, report)
        state.status = "complete"
        _persist_state(db, run, state)
        for stage in ("debate", "risk", "cio"):
            if stage in state.completed_stages:
                continue
            if stage == "debate":
                state.debate = run_debate(state.reports)
            elif stage == "risk":
                state.risk = run_risk(load_positions(db), universe_rows())
            elif stage == "cio":
                if state.debate is None or state.risk is None:
                    raise RuntimeError("debate/risk stages must run before the CIO")
                state.decision = run_cio(state.reports, state.debate, state.risk)
                _persist_state(db, run, state)
                _persist_decision(db, run, state)
            state.completed_stages.append(stage)
            _persist_state(db, run, state)
    except Exception as exc:  # checkpoint the failure, don't lose prior nodes
        logger.exception("research run %s failed", run.id)
        state.status = "failed"
        state.error = str(exc)
        _persist_state(db, run, state)
    return state


def list_runs(db: Session, limit: int = 50) -> list[tuple[AgentRun, dict]]:
    runs = db.scalars(
        select(AgentRun).order_by(AgentRun.id.desc()).limit(limit)
    ).all()
    out = []
    for run in runs:
        try:
            state = ResearchState.model_validate(run.state)
            out.append((run, state.model_dump(mode="json")))
        except Exception:
            out.append((run, {"status": run.status, "reports": {}}))
    return out


def get_run(db: Session, run_id: int) -> dict | None:
    run = db.get(AgentRun, run_id)
    if run is None:
        return None
    rows = db.scalars(
        select(AgentReportRow)
        .where(AgentReportRow.run_id == run_id)
        .order_by(AgentReportRow.id)
    ).all()
    state = ResearchState.model_validate(run.state)
    return {
        "run_id": run.id,
        "asset_address": run.asset_address,
        "symbol": run.symbol,
        "status": run.status,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
        "reports": [r.output for r in rows] or [rep.model_dump(mode="json") for rep in state.reports.values()],
        "debate": state.debate.model_dump(mode="json") if state.debate else None,
        "risk": state.risk.model_dump(mode="json") if state.risk else None,
        "decision": state.decision.model_dump(mode="json") if state.decision else None,
        "completed_stages": state.completed_stages,
        "error": state.error,
    }
