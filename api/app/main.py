import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from . import (agent_wallet, allocation, auth, autopilot, calc, config, execution,
               notify, performance, policy, portfolio, schema, standing_orders,
               trading, wallet)
from .agents import graph as research_graph
from .agents.data import load_context
from .agents.state import NODES
from .db import Base, SessionLocal, engine
from .models import (AgentReportRow, AgentRun, ApiKey, Asset, AuditLog, DecisionRow,
                     ExecutionLeg, Holding, ProposalRow, WalletAccount)
from .schemas import (AgentWalletEnabledIn, AgentWalletIn, AssetOut, AutopilotIn,
                      ExecutionRecordIn, HoldingIn,
                      HoldingOut, KeyIn, PolicyNotifyIn, PolicyRiskIn,
                      PolicyTargetsIn, PortfolioOut, ProposalApproveIn,
                      RebalanceIn, StandingOrderIn, TradeIn, WalletConnectIn,
                      WalletStatusOut)
from .sync import assets_are_stale, sync_assets

logging.basicConfig(level=logging.INFO)

# The audit trail and the dedicated decisions endpoint must agree on which
# decisions a viewer can see, so both read the same default cap.
DECISIONS_DEFAULT_LIMIT = 50

_fastapi_docs = {
    "title": "Portfolio Manager API",
    "version": "0.2.0",
    "description": (
        "Multi-user research and portfolio service for Coinbase tokenized "
        "stocks (B20) on Base. Market data and agent research are shared; each "
        "personal API key (POST /api/keys) owns one isolated simulated book, "
        "exposed to LLM apps at /mcp. Reference prices are not executable "
        "market prices. The manager holds no key by default; a user may register "
        "their own separate agent wallet so trades execute automatically from it."
    ),
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    schema.ensure_schema()
    Base.metadata.create_all(engine)
    autopilot_task = autopilot.start()
    orders_task = standing_orders.start()
    # The mounted MCP app shares this process; its session manager must run.
    from .mcp_server import mcp as mcp_server

    async with mcp_server.session_manager.run():
        yield
    standing_orders.stop(orders_task)
    autopilot.stop(autopilot_task)


app = FastAPI(**_fastapi_docs, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

MCP_MOUNT_PATH = "/mcp"


def _oid() -> int:
    """Owner of the request in flight.

    A personal API key or Base wallet address resolves to its own id (>0) and a
    fully isolated book. Callers with neither (-1) get the public research
    tools only: portfolio endpoints answer 401 with the one step needed instead
    of touching anyone's book.
    """
    owner_id = auth.owner()
    if owner_id < 0:
        raise HTTPException(
            401,
            "tell the agent your Base wallet address (0x…) so it can scope the "
            "portfolio to your own book, or send a personal key minted at "
            "POST /api/keys",
        )
    return owner_id


@app.middleware("http")
async def user_key_middleware(request, call_next):
    """Turn a personal API key or a Base wallet address into an owner, and scope
    the whole request to it.

    `/mcp` without either stays reachable for read-only research.
    """
    path = request.url.path.rstrip("/")
    is_mcp = path == MCP_MOUNT_PATH or path.startswith(MCP_MOUNT_PATH + "/")
    scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
    raw = supplied.strip() if scheme.lower() == "bearer" else ""
    raw = raw or request.headers.get("x-api-key", "").strip()

    owner_id = auth.ANONYMOUS
    raw_key = ""
    wallet_addr = ""
    if raw:
        with SessionLocal() as db:
            row = auth.resolve(db, raw)
        if row is None:
            return JSONResponse(
                {"detail": "unknown or revoked API key; mint one with "
                           "POST /api/keys"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        owner_id = row.id
        raw_key = raw
    elif request.headers.get("x-anonymous") != "1":
        # No key: the Base wallet address the user already connected in their
        # own LLM selects their own private book (one address, one book).
        supplied_addr = (request.headers.get("x-wallet-address", "").strip()
                         or request.query_params.get("wallet", "").strip())
        wallet_addr = auth.normalize_address(supplied_addr) or ""
        if supplied_addr and not wallet_addr:
            return JSONResponse(
                {"detail": "X-Wallet-Address / wallet must be a 0x… Base address"},
                status_code=400,
            )
        if wallet_addr:
            with SessionLocal() as db:
                owner_id = auth.wallet_owner(db, wallet_addr)

    ctx_owner = auth.current_owner.set(owner_id)
    ctx_key = auth.current_key.set(raw_key)
    ctx_wallet = auth.current_wallet.set(wallet_addr)
    ctx_ip = auth.current_client_ip.set(
        request.client.host if request.client else "")
    try:
        return await call_next(request)
    finally:
        auth.current_owner.reset(ctx_owner)
        auth.current_key.reset(ctx_key)
        auth.current_wallet.reset(ctx_wallet)
        auth.current_client_ip.reset(ctx_ip)


def _reference_prices() -> tuple[dict[str, float], str, str]:
    """DEX reference prices from the discovery snapshot (labeled, not executable)."""
    return portfolio.reference_prices()


@app.get("/health")
def health():
    with SessionLocal():
        pass
    return {"ok": True}


@app.get("/api/assets", response_model=list[AssetOut])
def list_assets(search: str = "", refresh: bool = False):
    with SessionLocal() as db:
        if refresh or assets_are_stale(db):
            sync_assets(db)
        q = db.query(Asset).order_by(Asset.symbol)
        if search:
            q = q.filter(Asset.symbol.ilike(f"%{search}%") | Asset.name.ilike(f"%{search}%"))
        return [AssetOut.model_validate(a, from_attributes=True) for a in q.all()]


@app.get("/api/assets/{address}", response_model=AssetOut)
def get_asset(address: str):
    with SessionLocal() as db:
        a = db.get(Asset, address.lower()) or db.get(Asset, address)
        if not a:
            raise HTTPException(404, "asset not found; sync assets first")
        return AssetOut.model_validate(a, from_attributes=True)


def _positions(db) -> list[tuple[Holding, calc.Position]]:
    prices, source, _ = portfolio.reference_prices()
    held = db.query(Holding).filter(Holding.owner_id == _oid()).order_by(Holding.id).all()
    addresses = [h.asset_address for h in held if h.asset_address]
    assets = {a.contract_address: a for a in db.query(Asset).filter(Asset.contract_address.in_(addresses or [""]))}
    out = []
    for h in held:
        price = None
        sym = None
        fetched = None
        if h.book == "cash":
            price = calc.CASH_USD_PRICE
            sym = "USDC"
            source_h = "static_cash_usd"
        else:
            a = assets.get(h.asset_address)
            sym = a.symbol if a else None
            price = prices.get((h.asset_address or "").lower())
            source_h = source if price is not None else None
        out.append((h, calc.Position(book=h.book, asset_address=h.asset_address, symbol=sym,
                                     quantity=float(h.quantity), reference_price=price,
                                     price_source=source_h, price_fetched_at=fetched)))
    return out


@app.get("/api/portfolio", response_model=PortfolioOut)
def get_portfolio():
    with SessionLocal() as db:
        pairs = _positions(db)
        if not pairs:
            raise HTTPException(404, "portfolio empty; run the seed script")
        try:
            summary = calc.portfolio_summary([p for _, p in pairs])
        except ValueError as e:
            raise HTTPException(503, str(e))
        holdings = [
            HoldingOut(
                id=h.id, book=h.book, asset_address=h.asset_address, symbol=p.symbol,
                quantity=float(h.quantity), label=h.label,
                reference_price=p.reference_price, price_source=p.price_source,
                value_usd=calc.position_value(p),
            )
            for h, p in pairs
        ]
        return PortfolioOut(label="SIMULATED", holdings=holdings, **{
            k: summary[k] for k in ("total_value_usd", "unpriced_positions", "allocation_usd", "weights")
        })


@app.post("/api/portfolio/holdings", response_model=HoldingOut, status_code=201, include_in_schema=False)
def add_holding(body: HoldingIn):
    raise HTTPException(
        410, "manual holdings are retired: the chain is the source of truth — "
             "POST /api/wallet/sync to read real balances")


@app.delete("/api/portfolio/holdings/{holding_id}", status_code=204, include_in_schema=False)
def delete_holding(holding_id: int):
    raise HTTPException(
        410, "manual holdings are retired: the chain is the source of truth — "
             "POST /api/wallet/sync to read real balances")


# ---------- Phase 4: allocation, drift, rebalancing proposals ----------


@app.get("/api/allocation/drift")
def get_drift():
    with SessionLocal() as db:
        owner_id = _oid()
        targets = policy.targets(db, owner_id)
        band = policy.band(db, owner_id)
        positions = portfolio.load_positions(db, owner_id=owner_id)
        return {"drift": allocation.drift(positions, targets=targets, band=band),
                "targets": targets, "band": band}


@app.get("/api/allocation/plan")
def get_plan():
    with SessionLocal() as db:
        owner_id = _oid()
        positions = portfolio.load_positions(db, owner_id=owner_id)
        return allocation.plan(positions, portfolio.universe_rows(),
                               targets=policy.targets(db, owner_id),
                               band=policy.band(db, owner_id))


@app.get("/api/policy")
def get_policy():
    """This book's targets, rebalance band, risk limits and webhook."""
    with SessionLocal() as db:
        return policy.summarize(db, _oid())


@app.put("/api/policy/targets")
def put_policy_targets(body: PolicyTargetsIn):
    with SessionLocal() as db:
        try:
            return policy.set_targets(db, _oid(), body.targets, body.band)
        except ValueError as e:
            raise HTTPException(400, str(e))


@app.put("/api/policy/risk")
def put_policy_risk(body: PolicyRiskIn):
    with SessionLocal() as db:
        try:
            return {"risk": policy.set_risk(db, _oid(), body.risk)}
        except ValueError as e:
            raise HTTPException(400, str(e))


@app.put("/api/policy/notify")
def put_policy_notify(body: PolicyNotifyIn):
    with SessionLocal() as db:
        try:
            url = policy.set_webhook(db, _oid(), body.webhook_url)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"webhook_url": url}


@app.get("/api/performance")
def get_performance():
    """Cost basis, realized and unrealized P&L for this book."""
    with SessionLocal() as db:
        return performance.report(db, _oid())


@app.get("/api/orders")
def list_standing_orders():
    with SessionLocal() as db:
        return {"orders": standing_orders.list_orders(db, _oid())}


@app.post("/api/orders", status_code=201)
def create_standing_order(body: StandingOrderIn):
    with SessionLocal() as db:
        try:
            row = standing_orders.create(
                db, _oid(), body.kind, body.symbol, body.notional_usd,
                body.quantity, body.trigger_price, body.interval_days, body.book)
        except (standing_orders.OrderError, trading.TradeError) as e:
            raise HTTPException(400, str(e))
        return standing_orders._as_dict(row)


@app.delete("/api/orders/{order_id}", status_code=200)
def cancel_standing_order(order_id: int):
    with SessionLocal() as db:
        try:
            return standing_orders.cancel(db, _oid(), order_id)
        except standing_orders.OrderError as e:
            raise HTTPException(400, str(e))


@app.post("/api/orders/run")
def run_standing_orders():
    """Check every active order against the reference price and file proposals
    for the ones that trigger. Run this from the app or a scheduled job."""
    owner_id = _oid()
    address = _wallet_address()
    with SessionLocal() as db:
        return standing_orders.evaluate(db, owner_id, address)


@app.post("/api/proposals", status_code=201)
def create_proposal():
    """Generate a rebalance proposal (drift + trade plan) pending approval."""
    owner_id = _oid()
    with SessionLocal() as db:
        targets = policy.targets(db, owner_id)
        band = policy.band(db, owner_id)
        positions = portfolio.load_positions(db, owner_id=owner_id)
        drift_rows = allocation.drift(positions, targets=targets, band=band)
        plan = allocation.plan(positions, portfolio.universe_rows(),
                               targets=targets, band=band)
        row = ProposalRow(owner_id=owner_id, drift_payload={"rows": drift_rows},
                          plan_payload=plan, status="pending")
        db.add(row)
        db.add(AuditLog(owner_id=owner_id, actor="allocation_engine", action="proposal.created",
                        payload={"orders": len(plan["orders"])}))
        db.commit()
        notify.notify(db, owner_id, "proposal.created",
                      {"proposal_id": row.id, "orders": len(plan["orders"])})
        return {"id": row.id, "status": row.status, "orders": plan["orders"],
                "net_cash_usd": plan.get("net_cash_usd"), "created_at": row.created_at}


@app.get("/api/proposals")
def list_proposals(limit: int = Query(default=50, ge=1, le=200)):
    with SessionLocal() as db:
        rows = (db.query(ProposalRow).filter(ProposalRow.owner_id == _oid())
                  .order_by(ProposalRow.id.desc()).limit(limit).all())
        return [
            {
                "id": r.id, "status": r.status,
                "orders": len(r.plan_payload.get("orders", [])),
                "net_cash_usd": r.plan_payload.get("net_cash_usd"),
                "created_at": r.created_at, "decided_at": r.decided_at,
            }
            for r in rows
        ]


def _get_proposal(db, proposal_id: int) -> ProposalRow:
    r = db.get(ProposalRow, proposal_id)
    if r is None or r.owner_id != _oid():
        raise HTTPException(404, "proposal not found")
    return r


@app.get("/api/proposals/{proposal_id}")
def get_proposal(proposal_id: int):
    with SessionLocal() as db:
        r = _get_proposal(db, proposal_id)
        return {"id": r.id, "status": r.status, "drift": r.drift_payload,
                "plan": r.plan_payload, "cio_gate": r.cio_gate,
                "created_at": r.created_at, "decided_at": r.decided_at}


def _apply_order(db, order: dict, owner_id: int) -> None:
    """Apply one planned order to the owner's simulated book: adjust the existing
    holding, or create one when the target symbol is not held yet."""
    addr = order["asset_address"]
    qty = float(order["quantity"])
    if order["side"] == "sell":
        held = db.query(Holding).filter(Holding.asset_address == addr,
                                        Holding.book == order["book"],
                                        Holding.owner_id == owner_id).all()
        remaining = qty
        for h in held:
            if remaining <= 0:
                break
            take = min(float(h.quantity), remaining)
            h.quantity = float(h.quantity) - take
            remaining -= take
            if h.quantity <= 0:
                db.delete(h)
    else:
        h = db.query(Holding).filter(Holding.asset_address == addr,
                                     Holding.book == order["book"],
                                     Holding.owner_id == owner_id).first()
        if h:
            h.quantity = float(h.quantity) + qty
        else:
            db.add(Holding(book=order["book"], asset_address=addr, quantity=qty,
                           label="demo", owner_id=owner_id))
    db.add(AuditLog(owner_id=owner_id, actor="allocation_engine",
                    action=f"proposal.applied.{order['side']}",
                    payload={"symbol": order["symbol"], "asset_address": addr,
                             "quantity": round(qty, 8),
                             "notional_usd": order["notional_usd"]}))


@app.post("/api/proposals/{proposal_id}/approve")
def approve_proposal(proposal_id: int, body: ProposalApproveIn | None = None):
    """User approval. Default mode `simulated`: apply every order to the
    caller's simulated book. Mode `wallet` executes the plan as real swaps
    through Coinbase Wallet MCP — the user's own wallet signs, the manager
    never holds keys. The simulated book is NOT touched in wallet mode; the
    wallet's on-chain balances (via /api/wallet/sync) are the source of truth."""
    mode = (body.mode if body else None) or "simulated"
    with SessionLocal() as db:
        r = _get_proposal(db, proposal_id)
        if r.status != "pending":
            raise HTTPException(409, f"proposal already {r.status}")
        if mode == "auto":
            return _approve_auto_mode(db, r)
        if mode == "wallet":
            return _approve_wallet_mode(db, r)
        orders = r.plan_payload.get("orders", [])
        for o in orders:
            _apply_order(db, o, r.owner_id)
        r.status = "approved"
        r.decided_at = datetime.now(timezone.utc)
        db.add(AuditLog(owner_id=r.owner_id, actor="user", action="proposal.approved",
                        payload={"proposal_id": r.id, "orders": len(orders)}))
        db.commit()
        return {"id": r.id, "status": r.status, "applied_orders": len(orders),
                "mode": "simulated"}


def _approve_wallet_mode(db, r: ProposalRow):
    acct = db.query(WalletAccount).filter_by(owner_id=r.owner_id).one_or_none()
    if acct is None or not acct.verified:
        raise HTTPException(409, "wallet mode needs a verified wallet: POST /api/wallet/connect with a signature first")
    if not execution.configured():
        raise HTTPException(503, "Wallet MCP is not configured on the server (WALLET_MCP_URL); wallet mode is unavailable")
    orders = r.plan_payload.get("orders", [])
    try:
        result = execution.execute_proposal(db, r, acct.address)
    except execution.ExecutionError as e:
        db.add(AuditLog(owner_id=r.owner_id, actor="execution", action="proposal.execution.refused",
                        payload={"proposal_id": r.id, "reason": str(e)[:500]}))
        db.commit()
        # nothing executed: the proposal stays pending so approval can be retried
        raise HTTPException(502, f"wallet execution refused, proposal still pending: {e}")
    r.status = "approved" if result["failed"] is None else "execution_failed"
    r.decided_at = datetime.now(timezone.utc)
    db.add(AuditLog(owner_id=r.owner_id, actor="user", action="proposal.approved",
                    payload={"proposal_id": r.id, "orders": len(orders), "mode": "wallet"}))
    db.commit()
    legs = db.query(ExecutionLeg).filter_by(proposal_id=r.id).order_by(ExecutionLeg.id).all()
    return {"id": r.id, "status": r.status, "mode": "wallet",
            "wallet": acct.address, **result,
            "legs": execution.leg_summary(legs)}


def _approve_auto_mode(db, r: ProposalRow):
    """Execute with the owner's own agent wallet: the manager signs, no wallet-app tap."""
    acct = db.query(WalletAccount).filter_by(owner_id=r.owner_id).one_or_none()
    if acct is None:
        raise HTTPException(409, "no wallet on this book yet")
    try:
        trading.prepare(db, r, acct.address)
    except trading.TradeError as e:
        raise HTTPException(409, f"this proposal cannot be executed: {e}")
    result = execution.auto_execute(db, r)
    if result is None:
        raise HTTPException(409, "no agent wallet registered: POST /api/agent-wallet with the private key of the wallet that trades for you")
    r.decided_at = datetime.now(timezone.utc)
    db.add(AuditLog(owner_id=r.owner_id, actor="user", action="proposal.approved",
                    payload={"proposal_id": r.id, "mode": "auto",
                             "auto_result": {k: v for k, v in result.items()
                                             if k != "error"}}))
    db.commit()
    legs = db.query(ExecutionLeg).filter_by(proposal_id=r.id).order_by(ExecutionLeg.id).all()
    return {"id": r.id, "status": r.status, "mode": "auto", **result,
            "legs": execution.leg_summary(legs)}


@app.get("/api/proposals/{proposal_id}/execution")
def proposal_execution(proposal_id: int):
    """Execution legs (swaps) recorded for a proposal, newest plan first."""
    with SessionLocal() as db:
        r = _get_proposal(db, proposal_id)
        legs = db.query(ExecutionLeg).filter_by(proposal_id=r.id) \
                   .order_by(ExecutionLeg.id).all()
        return {"proposal_id": r.id, "legs": execution.leg_summary(legs)}


@app.post("/api/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: int):
    with SessionLocal() as db:
        r = _get_proposal(db, proposal_id)
        if r.status != "pending":
            raise HTTPException(409, f"proposal already {r.status}")
        r.status = "rejected"
        r.decided_at = datetime.now(timezone.utc)
        db.add(AuditLog(owner_id=r.owner_id, actor="user", action="proposal.rejected",
                        payload={"proposal_id": r.id}))
        db.commit()
        return {"id": r.id, "status": r.status}


# ---------- Phase 5: decision history, agent activity, reliability ----------


@app.get("/api/history")
def decision_history(limit: int = Query(default=100, ge=1, le=500)):
    """Unified audit trail for the caller's book plus shared research decisions."""
    owner_id = _oid()
    with SessionLocal() as db:
        events: list[dict] = []
        for r in db.query(DecisionRow).order_by(DecisionRow.id.desc()).limit(min(limit, DECISIONS_DEFAULT_LIMIT)).all():
            events.append({
                "kind": "cio_decision", "id": r.id, "run_id": r.run_id,
                "symbol": r.symbol, "verdict": r.verdict, "action": r.action,
                "score": float(r.score), "confidence": float(r.confidence),
                "risk_blockers": (r.payload or {}).get("risk_blockers", []),
                "created_at": r.created_at,
            })
        proposals = (db.query(ProposalRow).filter(ProposalRow.owner_id == owner_id)
                       .order_by(ProposalRow.id.desc()).limit(limit).all())
        for p in proposals:
            events.append({
                "kind": "rebalance_proposal", "id": p.id, "status": p.status,
                "orders": len(p.plan_payload.get("orders", [])),
                "net_cash_usd": p.plan_payload.get("net_cash_usd"),
                "created_at": p.created_at, "decided_at": p.decided_at,
            })
        audits = (db.query(AuditLog).filter(AuditLog.owner_id == owner_id)
                    .order_by(AuditLog.id.desc()).limit(limit).all())
        for a in audits:
            events.append({
                "kind": "audit", "id": a.id, "actor": a.actor, "action": a.action,
                "payload": a.payload, "created_at": a.created_at,
            })
        def _utc(dt):
            if dt is None:
                return None
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

        events.sort(key=lambda e: _utc(e["created_at"]) or "", reverse=True)
        return events[:limit]


@app.get("/api/agents/activity")
def agent_activity(limit: int = Query(default=100, ge=1, le=500)):
    """Per-agent stats: runs, stance distribution, avg confidence, data quality."""
    with SessionLocal() as db:
        rows = db.query(AgentReportRow).order_by(AgentReportRow.id.desc()).limit(limit).all()
        stats: dict[str, dict] = {}
        for r in rows:
            s = stats.setdefault(r.agent, {
                "agent": r.agent, "reports": 0,
                "stances": {"bullish": 0, "bearish": 0, "neutral": 0, "no_view": 0},
                "confidence_sum": 0.0,
                "quality": {"live": 0, "snapshot": 0, "stale": 0, "unavailable": 0},
            })
            s["reports"] += 1
            s["stances"][r.stance] = s["stances"].get(r.stance, 0) + 1
            s["confidence_sum"] += float(r.output.get("confidence", 0))
            q = r.output.get("data_quality", "unavailable")
            s["quality"][q] = s["quality"].get(q, 0) + 1
        out = []
        for s in stats.values():
            n = s.pop("reports")
            s["reports"] = n
            s["avg_confidence"] = round(s.pop("confidence_sum") / n, 3) if n else 0.0
            out.append(s)
        out.sort(key=lambda s: s["agent"])
        return out


@app.get("/api/health")
def health():
    """Reliability probe: DB, agent runs, latest decision freshness."""
    with SessionLocal() as db:
        try:
            db.execute(select(1))
            db_ok = True
        except Exception:
            db_ok = False
        runs = db.query(AgentRun).count()
        failed = db.query(AgentRun).filter(AgentRun.status == "failed").count()
        last_dec = db.query(DecisionRow).order_by(DecisionRow.id.desc()).first()
        return {
            "status": "ok" if db_ok else "degraded",
            "database": db_ok,
            "agent_runs": runs,
            "agent_runs_failed": failed,
            "last_decision_at": last_dec.created_at if last_dec else None,
            "time": datetime.now(timezone.utc),
        }


# ---------- Agent research (Phase 2) ----------


@app.get("/api/research/agents")
def list_agents():
    return {
        "agents": [
            {"name": n, "description": _AGENT_DESCRIPTIONS[n]} for n in NODES
        ]
    }


_AGENT_DESCRIPTIONS = {
    "fundamentals": "Corporate/token identity from synced Coinbase metadata",
    "technical": "DEX price, volume, turnover from the market snapshot",
    "liquidity": "Pool depth and estimated slippage for a reference trade",
    "valuation": "Price vs NAV availability; flags what cannot be computed",
    "quant_risk": "Deterministic liquidity/flow risk flags",
    "contrarian": "Independent challenge to the other agents' claims",
}


@app.post("/api/research/runs/{address}", status_code=201)
def start_research_run(address: str, request: Request = None):
    if auth.owner() < 1:  # research is open to everyone, with a fair-use limit
        internal = request is not None and request.headers.get("x-anonymous") == "1"
        bucket = f"research:{'mcp' if internal else (auth.current_client_ip.get() or 'local')}"
        if auth.rate_limited(bucket, 300 if internal else 60, 3600):
            raise HTTPException(
                429, "anonymous research limit reached; "
                     "create a personal key with POST /api/keys")
    with SessionLocal() as db:
        ctx = load_context(db, address) or load_context(db, address.lower())
        if ctx is None:
            raise HTTPException(404, "asset not found; sync assets first")
        try:
            state = research_graph.start_run(db, ctx.address)
        except LookupError as e:
            raise HTTPException(404, str(e))
        return {
            "run_id": state.run_id,
            "asset_address": state.asset_address,
            "symbol": state.symbol,
            "status": state.status,
            "completed_nodes": state.completed_nodes,
            "reports": [r.model_dump(mode="json") for r in state.reports.values()],
            "error": state.error,
        }


@app.get("/api/research/runs")
def list_research_runs():
    with SessionLocal() as db:
        pairs = research_graph.list_runs(db)
        return [
            {
                "run_id": run.id,
                "symbol": run.symbol,
                "asset_address": run.asset_address,
                "status": run.status,
                "updated_at": run.updated_at,
                "agents_done": len(state.get("reports", {})),
            }
            for run, state in pairs
        ]


@app.get("/api/research/runs/{run_id}")
def get_research_run(run_id: int):
    with SessionLocal() as db:
        out = research_graph.get_run(db, run_id)
        if out is None:
            raise HTTPException(404, "run not found")
        return out


@app.post("/api/research/runs/{run_id}/resume")
def resume_research_run(run_id: int):
    with SessionLocal() as db:
        try:
            state = research_graph.resume_run(db, run_id)
        except LookupError as e:
            raise HTTPException(404, str(e))
        return {
            "run_id": state.run_id,
            "status": state.status,
            "completed_nodes": state.completed_nodes,
            "error": state.error,
        }


# ---------- Phase 3: debate, risk, CIO decision ----------


@app.get("/api/research/runs/{run_id}/decision")
def get_run_decision(run_id: int):
    with SessionLocal() as db:
        row = db.get(AgentRun, run_id)
        if row is None:
            raise HTTPException(404, "run not found")
        stored = row.state or {}
        if not stored.get("decision"):
            raise HTTPException(404, "decision not produced yet for this run")
        return stored["decision"]


@app.get("/api/decisions")
def list_decisions(limit: int = Query(default=DECISIONS_DEFAULT_LIMIT, ge=1, le=200)):
    with SessionLocal() as db:
        rows = (
            db.query(DecisionRow)
            .order_by(DecisionRow.id.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": r.id,
                "run_id": r.run_id,
                "symbol": r.symbol,
                "asset_address": r.asset_address,
                "verdict": r.verdict,
                "action": r.action,
                "confidence": float(r.confidence),
                "score": float(r.score),
                "risk_blockers": (r.payload or {}).get("risk_blockers", []),
                "created_at": r.created_at,
            }
            for r in rows
        ]


# ---------- Personal API keys: one key, one private book ----------


@app.post("/api/keys", status_code=201)
def create_personal_key(body: KeyIn | None = None, request: Request = None):
    """Create a personal, isolated book and return its key once.

    Open to anyone (rate limited per address): this is how a new user joins.
    Only a hash is stored, so the key cannot be shown again.
    """
    client = (request.client.host if request and request.client else "unknown")
    internal = request is not None and request.headers.get("x-anonymous") == "1"
    bucket = f"keys:{'mcp' if internal else client}"
    if auth.rate_limited(bucket, 100 if internal else 10, 3600):
        raise HTTPException(429, "too many keys from this address; try again later")
    label = (body.label if body else "") or ""
    with SessionLocal() as db:
        raw, row = auth.create_key(db, label)
    return {
        "api_key": raw,
        "prefix": row.prefix,
        "label": row.label,
        "owner_id": row.id,
        "note": "store it now: only a hash is kept, the key cannot be shown again",
        "use": "send it as 'Authorization: Bearer <api_key>' (or X-API-Key) on /mcp "
               "and /api; the research tools work without a key",
    }


@app.get("/api/keys/me")
def whoami():
    """Is a personal key in use on this request, and which book does it own?"""
    owner_id = auth.owner()
    if owner_id < 1:
        return {"personal_key": False, "owner_id": owner_id,
                "note": "no identity on this request: research only — send a "
                        "Base wallet address (X-Wallet-Address / wallet) or a "
                        "personal key to use your own book"}
    with SessionLocal() as db:
        row = db.get(ApiKey, owner_id)
    if row.wallet_address:
        return {"personal_key": False, "wallet": row.wallet_address,
                "owner_id": owner_id, "created_at": row.created_at,
                "last_used_at": row.last_used_at,
                "note": "book scoped to this Base wallet address"}
    return {"personal_key": True, "owner_id": owner_id, "prefix": row.prefix,
            "label": row.label, "created_at": row.created_at,
            "last_used_at": row.last_used_at}


@app.delete("/api/keys/me", status_code=204)
def revoke_my_key():
    """Revoke the key used on this request. Its book stays stored but is closed."""
    owner_id = _oid()
    if owner_id < 1:
        raise HTTPException(409, "no personal key on this request: nothing to revoke")
    with SessionLocal() as db:
        row = db.get(ApiKey, owner_id)
        if row is not None and row.wallet_address:
            raise HTTPException(
                409,
                "this book is keyed to the Base wallet address; there is no "
                "key to revoke",
            )
        if row is not None:
            row.revoked = True
            db.commit()


# ---------- Wallet connection (read-only, Base) + autopilot ----------


def _wallet_status(db) -> WalletStatusOut:
    owner_id = _oid()
    acct = db.query(WalletAccount).filter_by(owner_id=owner_id).one_or_none()
    if acct is None:
        return WalletStatusOut(address=None)
    positions = db.query(Holding).filter_by(label=wallet.WALLET_LABEL,
                                            owner_id=owner_id).count()
    agent = agent_wallet.enabled_for(db, owner_id)
    execution_text = (
        f"automatic — the agent wallet {agent.address[:6]}…{agent.address[-4:]} "
        "signs and sends swaps on Base" if agent else
        "read-only — proposals wait for your approval")
    if not positions:
        return WalletStatusOut(
            address=acct.address, verified=acct.verified, autopilot=acct.autopilot,
            interval_minutes=acct.interval_minutes,
            last_sync_at=acct.last_sync_at.isoformat() if acct.last_sync_at else None,
            last_scan_at=acct.last_scan_at.isoformat() if acct.last_scan_at else None,
            positions=0, total_value_usd=None, execution=execution_text)
    pos = portfolio.load_positions(db, owner_id=owner_id)
    wallet_pos = [p for p in pos if p.book == "cash"] + [
        p for p in pos if p.book != "cash"]
    total = sum((p.quantity * p.reference_price or 0.0) if p.reference_price is not None else 0.0
                for p in wallet_pos)
    return WalletStatusOut(
        address=acct.address,
        verified=acct.verified,
        autopilot=acct.autopilot,
        interval_minutes=acct.interval_minutes,
        last_sync_at=acct.last_sync_at.isoformat() if acct.last_sync_at else None,
        last_scan_at=acct.last_scan_at.isoformat() if acct.last_scan_at else None,
        positions=positions,
        total_value_usd=total,
        execution=execution_text,
    )


@app.get("/api/wallet/status", response_model=WalletStatusOut)
def wallet_status():
    with SessionLocal() as db:
        return _wallet_status(db)


@app.get("/api/agent-wallet")
def agent_wallet_status():
    """Status of the user's own agent wallet. The address and expiry only;
    the stored key is never returned."""
    owner_id = _oid()
    with SessionLocal() as db:
        return agent_wallet.public(agent_wallet.get(db, owner_id))


@app.post("/api/agent-wallet")
def agent_wallet_register(body: AgentWalletIn):
    """Register the user's own separate agent wallet so trades execute without a
    wallet-app signature. The key is encrypted at rest (keystore) and used only
    to sign this user's swaps on Base."""
    owner_id = _oid()
    with SessionLocal() as db:
        try:
            info = agent_wallet.register(db, owner_id, body.private_key,
                                         enabled=body.enabled)
        except agent_wallet.WalletKeyError as e:
            raise HTTPException(400, str(e))
        return info


@app.post("/api/agent-wallet/enabled")
def agent_wallet_set_enabled(body: AgentWalletEnabledIn):
    """Turn automatic execution on or off without removing the key."""
    owner_id = _oid()
    with SessionLocal() as db:
        try:
            return agent_wallet.set_enabled(db, owner_id, body.enabled)
        except agent_wallet.WalletKeyError as e:
            raise HTTPException(404, str(e))


@app.delete("/api/agent-wallet")
def agent_wallet_delete():
    """Forget the agent wallet key. Open proposals stay pending; funds are untouched."""
    owner_id = _oid()
    with SessionLocal() as db:
        return agent_wallet.remove(db, owner_id)


@app.post("/api/wallet/connect", response_model=WalletStatusOut, status_code=201)
def wallet_connect(body: WalletConnectIn):
    """Track a Base wallet. With message+signature it verifies ownership (EIP-191);
    without them it is unverified read-only tracking of public balances."""
    owner_id = _oid()
    with SessionLocal() as db:
        wallet.connect_wallet(db, body.address, body.message, body.signature,
                              owner_id=owner_id)
        return _wallet_status(db)


@app.post("/api/wallet/sync", response_model=WalletStatusOut)
def wallet_sync():
    """Read live on-chain balances via eth_call and replace wallet-labeled holdings."""
    owner_id = _oid()
    with SessionLocal() as db:
        acct = db.query(WalletAccount).filter_by(owner_id=owner_id).one_or_none()
        if acct is None:
            raise HTTPException(404, "no wallet connected; POST /api/wallet/connect first")
        try:
            wallet.sync_wallet_holdings(db, acct.address, owner_id=owner_id)
        except Exception as e:
            raise HTTPException(502, f"Base RPC failed: {e}")
        return _wallet_status(db)


@app.post("/api/wallet/autopilot", response_model=WalletStatusOut)
def wallet_autopilot(body: AutopilotIn):
    """Turn the monitoring agent on/off. It files pending proposals only —
    approval and any future execution always stay with the human."""
    owner_id = _oid()
    with SessionLocal() as db:
        acct = db.query(WalletAccount).filter_by(owner_id=owner_id).one_or_none()
        if acct is None:
            raise HTTPException(404, "no wallet connected; POST /api/wallet/connect first")
        if body.enabled and not acct.verified:
            raise HTTPException(409, "verify wallet ownership (sign) before enabling autopilot")
        acct.autopilot = body.enabled
        acct.interval_minutes = max(5, min(1440, body.interval_minutes))
        db.add(AuditLog(owner_id=owner_id, actor="user", action="autopilot.set",
                        payload={"enabled": acct.autopilot,
                                 "interval_minutes": acct.interval_minutes}))
        db.commit()
        return _wallet_status(db)

# ---------- Buy, sell and rebalance on the user's own wallet ---------------
# The wallet address identifies the book (X-Wallet-Address header); the user's
# own wallet MCP in their LLM signs every swap, so these endpoints size the
# order, prepare the exact swaps and record what the wallet reported.

def _wallet_address(fallback: str | None = None) -> str:
    return (auth.current_wallet.get() or fallback or "").strip().lower()


@app.post("/api/wallet/trade", status_code=201)
def wallet_trade(body: TradeIn):
    """Size one buy or sell, file a pending proposal and prepare the exact
    swaps the user's wallet signs. Nothing moves on this call."""
    owner_id = _oid()
    address = _wallet_address()
    with SessionLocal() as db:
        sync_note = trading.try_sync(db, owner_id, address)
        try:
            out = trading.trade(db, owner_id, body.side,
                                body.symbol or body.asset_address or "", address,
                                body.notional_usd, body.quantity, body.book,
                                allow_stale=body.allow_stale)
        except trading.TradeError as e:
            raise HTTPException(400, str(e))
    return {**out, "balance_sync": sync_note}


@app.post("/api/wallet/rebalance", status_code=201)
def wallet_rebalance(body: RebalanceIn | None = None):
    """One rebalancing pass: refresh balances, plan from drift, file a pending
    proposal and prepare every swap leg for the user's wallet."""
    owner_id = _oid()
    address = _wallet_address(body.wallet if body else None)
    with SessionLocal() as db:
        sync_note = trading.try_sync(db, owner_id, address)
        try:
            out = trading.rebalance(db, owner_id, address)
        except trading.TradeError as e:
            raise HTTPException(400, str(e))
    return {**out, "balance_sync": sync_note}


@app.post("/api/proposals/{proposal_id}/execution/prepare")
def proposal_execution_prepare(proposal_id: int):
    """Create (once) the pending swap legs and return the exact wallet MCP
    `swap` arguments: wallet_address, from_token, to_token, from_amount, base."""
    address = _wallet_address()
    with SessionLocal() as db:
        r = _get_proposal(db, proposal_id)
        if r.status in ("rejected", "executed"):
            raise HTTPException(409, f"proposal already {r.status}")
        try:
            legs = trading.prepare(db, r, address)
        except trading.TradeError as e:
            raise HTTPException(400, str(e))
        return {"proposal_id": r.id, "status": r.status,
                "swaps": trading.swaps(legs, address),
                "next": ("call your wallet MCP swap tool once per item in swaps "
                         "(network base), then POST the result to "
                         f"/api/proposals/{r.id}/execution/record")}


@app.post("/api/proposals/{proposal_id}/execution/record")
def proposal_execution_record(proposal_id: int, body: ExecutionRecordIn):
    """Write back what the wallet reported: {leg_id, status, tx_hash} per leg."""
    address = _wallet_address()
    with SessionLocal() as db:
        r = _get_proposal(db, proposal_id)
        if r.status == "rejected":
            raise HTTPException(409, "proposal rejected")
        try:
            return trading.record(db, r, body.results, address)
        except trading.TradeError as e:
            raise HTTPException(400, str(e))


# ---------- MCP over streamable HTTP ---------------------------------------
# Mounted in the same process and port as the REST API, so a hosted API serves
# the tools over HTTPS at /mcp for any remote MCP client. The bearer middleware
# above guards this path; the tools themselves run against this same app with
# the same database, agents and audit log.

class _PathToMCPApp:
    """Serve the MCP app on exactly `/mcp` (and `/mcp/`) without a 307.

    A Starlette Mount redirects `/mcp` -> `/mcp/`, which drops the body of an
    MCP POST; register the ASGI app as an exact route and rewrite the path.
    """

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope = dict(scope, path="/", raw_path=b"/")
        await self.inner(scope, receive, send)


def _mount_mcp() -> None:
    """Attach the MCP app to the API's routes.

    Imported here rather than at module level: mcp_server calls back into this
    module's `app`, so the import stays inside the function that mounts it.
    """
    from mcp.server.transport_security import TransportSecuritySettings
    from starlette.routing import Route

    from .mcp_server import mcp as mcp_server

    allowed_hosts = [
        h.strip() for h in config.MCP_ALLOWED_HOSTS.split(",") if h.strip()
    ]
    mcp_asgi = _PathToMCPApp(
        mcp_server.streamable_http_app(
            streamable_http_path="/",
            transport_security=TransportSecuritySettings(
                enable_dns_rebinding_protection=bool(allowed_hosts),
                allowed_hosts=allowed_hosts,
            ),
        )
    )
    app.router.routes.append(Route(MCP_MOUNT_PATH, endpoint=mcp_asgi))
    app.router.routes.append(Route(MCP_MOUNT_PATH + "/", endpoint=mcp_asgi))


_mount_mcp()
