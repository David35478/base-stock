"""Wallet MCP execution: approved rebalance proposals become real swaps.

The manager still never holds keys. Execution goes through Coinbase's
Wallet MCP server (https://wallet-mcp.coinbase.com), where the user's own
self-custodial Coinbase Wallet signs every swap. This module is the client:
it converts the deterministic trade plan into USDC-routed swap legs, calls
the MCP server's swap tool over streamable HTTP, and records every leg
(request, raw response, tx hash if the server returns one) in
`execution_legs`. A failed leg stops the run — the remaining legs are left
`pending` so nothing is spent after a failure.

Opt-in by configuration: WALLET_MCP_URL must be set explicitly. Approval in
`wallet` mode without that configuration fails loudly instead of silently
falling back to the simulated book.

The swap tool name and argument names are not in a stable published schema
(the deeper Wallet MCP docs were unreachable when this was built), so the
tool name is configurable (WALLET_MCP_SWAP_TOOL, default `swap`) and the
client verifies it against the server's `tools/list` before calling,
failing with the server's actual tool list if it is missing.
"""

import json
import logging
import os
from datetime import timezone

import httpx
from sqlalchemy.orm import Session

from .models import Asset, AuditLog, ExecutionLeg, ProposalRow, WalletAccount

log = logging.getLogger(__name__)

WALLET_MCP_URL = os.environ.get("WALLET_MCP_URL", "")
WALLET_MCP_AUTH_TOKEN = os.environ.get("WALLET_MCP_AUTH_TOKEN", "")
WALLET_MCP_SWAP_TOOL = os.environ.get("WALLET_MCP_SWAP_TOOL", "swap")
PROTOCOL_VERSION = "2025-06-18"


class ExecutionError(RuntimeError):
    pass


def configured() -> bool:
    return bool(WALLET_MCP_URL)


def decimals_for(db: Session) -> dict[str, int]:
    from .wallet import USDC_BASE, USDC_DECIMALS
    d = {a.contract_address.lower(): a.decimals for a in db.query(Asset).all()}
    d[USDC_BASE] = USDC_DECIMALS
    return d


def swap_legs(orders: list[dict], decimals: dict[str, int]) -> list[dict]:
    """Convert plan orders to USDC-routed swap legs: every sell is
    token -> USDC, every buy is USDC -> token. Amounts are integers in base
    units (the only exact form on-chain). Sells first so the buys are funded."""
    from .wallet import USDC_BASE

    legs: list[dict] = []
    for o in orders:
        addr = (o["asset_address"] or "").lower()
        if not addr:
            continue  # cash book order: nothing to swap
        d = decimals.get(addr)
        if d is None:
            raise ExecutionError(
                f"no decimals known for {o['symbol']} ({addr}); refusing to size a swap")
        amount = int(round(float(o["quantity"]) * 10 ** d))
        if amount <= 0:
            raise ExecutionError(f"order for {o['symbol']} rounds to zero base units")
        legs.append({
            "symbol": o["symbol"],
            "book": o["book"],
            "side": o["side"],
            "from_token": addr if o["side"] == "sell" else USDC_BASE,
            "to_token": USDC_BASE if o["side"] == "sell" else addr,
            "from_amount_base_units": amount,
            "notional_usd_estimate": o["notional_usd"],
        })
    legs.sort(key=lambda l: 0 if l["side"] == "sell" else 1)  # sells fund the buys
    return legs


class WalletMCPClient:
    """Minimal MCP streamable-HTTP client: initialize -> tools/call."""

    def __init__(self, url: str = WALLET_MCP_URL, token: str = WALLET_MCP_AUTH_TOKEN):
        self.url = url
        self.token = token
        self._session_id: str | None = None
        self._next_id = 0

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json",
             "Accept": "application/json, text/event-stream"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if self._session_id:
            h["mcp-session-id"] = self._session_id
        return h

    def _post(self, client: httpx.Client, payload: dict) -> dict:
        r = client.post(self.url, json=payload, headers=self._headers(), timeout=30)
        r.raise_for_status()
        sid = r.headers.get("mcp-session-id")
        if sid:
            self._session_id = sid
        text = r.text.strip()
        if text.startswith("event:") or text.startswith("data:"):  # SSE framing
            for line in text.splitlines():
                if line.startswith("data:"):
                    text = line.removeprefix("data:").strip()
                    break
        return json.loads(text)

    def _rpc(self, client: httpx.Client, method: str, params: dict | None = None,
             notify: bool = False) -> dict | None:
        self._next_id += 1
        payload: dict = {"jsonrpc": "2.0", "method": method, "id": self._next_id}
        if params is not None:
            payload["params"] = params
        if notify:
            payload.pop("id")
        resp = self._post(client, payload)
        if notify:
            return None
        if "error" in resp:
            raise ExecutionError(f"MCP error on {method}: {resp['error']}")
        return resp.get("result", {})

    def initialize(self, client: httpx.Client) -> dict:
        result = self._rpc(client, "initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "portfolio-manager", "version": "0.1.0"},
        })
        self._rpc(client, "notifications/initialized", notify=True)
        return result or {}

    def list_tools(self, client: httpx.Client) -> list[dict]:
        result = self._rpc(client, "tools/list", {})
        return result.get("tools", [])

    def call(self, client: httpx.Client, name: str, arguments: dict) -> dict:
        result = self._rpc(client, "tools/call",
                           {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise ExecutionError(f"tool {name} failed: {json.dumps(result)[:500]}")
        return result

    def swap(self, wallet_address: str, from_token: str, to_token: str,
             from_amount_base_units: int) -> dict:
        """One swap through the user's wallet. Returns the MCP tool result;
        the raw response is stored on the leg — success is whatever the
        server reports, never assumed here."""
        with httpx.Client() as http:
            self.initialize(http)
            tools = self.list_tools(http)
            if WALLET_MCP_SWAP_TOOL not in {t.get("name") for t in tools}:
                raise ExecutionError(
                    f"tool '{WALLET_MCP_SWAP_TOOL}' not offered by Wallet MCP; "
                    f"server tools: {sorted(t.get('name') for t in tools)}")
            return self.call(http, WALLET_MCP_SWAP_TOOL, {
                "wallet_address": wallet_address,
                "from_token": from_token,
                "to_token": to_token,
                "from_amount": str(from_amount_base_units),
                "network": "base",
            })


def _result_text(result: dict) -> str:
    parts = result.get("content") or []
    texts = [p.get("text", "") for p in parts if isinstance(p, dict)]
    return "\n".join(t for t in texts if t)


def _tx_hash(text: str) -> str | None:
    """Pull an EVM tx hash (0x + 64 hex) out of the tool's response, if any."""
    for token in text.replace('"', " ").replace(",", " ").split():
        if token.startswith("0x") and len(token) == 66:
            try:
                int(token, 16)
                return token
            except ValueError:
                continue
    return None


def execute_proposal(db: Session, proposal: ProposalRow, address: str,
                     client: WalletMCPClient | None = None) -> dict:
    """Execute an approved proposal's plan through Wallet MCP. Sells run
    before buys; the first failed leg stops the run and the still-pending
    legs stay pending for review (never silently dropped, never re-invented)."""
    if client is None and not configured():
        raise ExecutionError(
            "Wallet MCP is not configured (set WALLET_MCP_URL); "
            "the simulated book is the only execution path until then")
    wallet_row = db.query(WalletAccount).filter_by(
        address=address.lower(), owner_id=proposal.owner_id).one_or_none()
    if wallet_row is None or not wallet_row.verified:
        raise ExecutionError("verified wallet required for execution")

    try:
        legs = swap_legs(proposal.plan_payload.get("orders", []), decimals_for(db))
    except ExecutionError:
        raise

    rows = [ExecutionLeg(proposal_id=proposal.id, **leg, status="pending")
            for leg in legs]
    db.add_all(rows)
    db.commit()

    executed, failed = 0, None
    for row in rows:
        if failed:
            continue  # stop spending after a failure; pending legs stay visible
        try:
            result = (client or WalletMCPClient()).swap(
                address, row.from_token, row.to_token, row.from_amount_base_units)
            text = _result_text(result)
            row.raw_response = {"text": text[:4000],
                                "structured": result.get("structuredContent")}
            row.tx_hash = _tx_hash(text)
            row.status = "confirmed"
            executed += 1
        except Exception as e:  # noqa: BLE001 — every failure mode is a leg failure
            row.status = "failed"
            row.raw_response = {"error": str(e)[:2000]}
            failed = str(e)
        db.commit()

    db.add(AuditLog(actor="execution", action="proposal.executed.wallet_mcp", payload={
        "proposal_id": proposal.id, "wallet": address.lower(),
        "confirmed": executed, "failed": failed, "legs": len(rows),
    }))
    db.commit()
    return {"proposal_id": proposal.id, "legs": len(rows), "confirmed": executed,
            "failed": failed, "status": "failed" if failed else "confirmed"}


def execute_proposal_agent(db: Session, proposal: ProposalRow,
                           rpc=None, account=None) -> dict:
    """Sign and send a proposal's swaps from the owner's own agent wallet.

    The legs were sized and given a slippage floor by `trading.prepare`, and
    those exact legs are reused, never re-derived: a leg without `min_out` is
    refused rather than swapped blind. A failed leg stops the run and the
    remaining legs stay `pending`; confirmed legs are never re-sent.
    """
    from . import agent_wallet, dex

    row = agent_wallet.get(db, proposal.owner_id)
    if row is None:
        raise ExecutionError("no agent wallet registered for automatic execution")
    if not row.enabled:
        raise ExecutionError("automatic execution is disabled for this agent wallet")
    acct = account or agent_wallet.account(db, proposal.owner_id)
    rpc = rpc or dex.BaseRpc()

    tracked = (db.query(WalletAccount)
                 .filter_by(owner_id=proposal.owner_id).one_or_none())
    if tracked is None or not tracked.verified:
        raise ExecutionError("the agent wallet is not the verified account of this book")

    rows = (db.query(ExecutionLeg).filter_by(proposal_id=proposal.id)
              .order_by(ExecutionLeg.id).all())
    if not rows:
        legs = swap_legs(proposal.plan_payload.get("orders", []), decimals_for(db))
        rows = [ExecutionLeg(proposal_id=proposal.id, **leg, status="pending")
                for leg in legs]
        db.add_all(rows)
        db.commit()
        for r in rows:
            db.refresh(r)

    executed, failed = 0, None
    for leg in rows:
        if failed:
            continue
        if leg.status == "confirmed":
            executed += 1
            continue
        if leg.min_out_base_units is None or int(leg.min_out_base_units) <= 0:
            failed = (f"leg {leg.id} has no slippage floor; refusing to swap "
                      "without a min_out")
            leg.status = "failed"
            leg.raw_response = {"error": failed}
            db.commit()
            continue
        try:
            tx_hash = dex.swap(rpc, acct, leg.from_token, leg.to_token,
                               int(leg.from_amount_base_units),
                               int(leg.min_out_base_units))
            leg.tx_hash = tx_hash
            leg.status = "confirmed"
            leg.raw_response = {"signed_by": "agent_wallet", "tx_hash": tx_hash}
            executed += 1
        except Exception as e:  # noqa: BLE001 — one bad leg must not spend further
            leg.status = "failed"
            leg.raw_response = {"error": str(e)[:2000]}
            failed = str(e)
        db.commit()

    if failed:
        proposal.status = "execution_failed"
    else:
        proposal.status = "executed"
    db.add(AuditLog(owner_id=proposal.owner_id, actor="execution",
                    action="proposal.executed.agent_wallet", payload={
                        "proposal_id": proposal.id, "wallet": row.address,
                        "confirmed": executed, "failed": failed,
                        "legs": len(rows)}))
    db.commit()
    return {"proposal_id": proposal.id, "mode": "auto", "legs": len(rows),
            "confirmed": executed, "failed": failed,
            "status": "failed" if failed else "confirmed",
            "wallet": row.address}


def auto_execute(db: Session, proposal: ProposalRow, rpc=None) -> dict | None:
    """Run the proposal now when this owner registered an agent wallet.

    Returns None when automatic execution is off, so the caller keeps the
    normal prepare-and-approve flow. A chain failure is reported, not raised:
    the proposal stays visible and its unspent legs stay pending.
    """
    from . import agent_wallet

    row = agent_wallet.enabled_for(db, proposal.owner_id)
    if row is None:
        return None
    try:
        result = execute_proposal_agent(db, proposal, rpc=rpc)
        agent_wallet.mark_used(db, proposal.owner_id)
        return result
    except Exception as e:  # noqa: BLE001
        log.warning("automatic execution failed for proposal %s: %s",
                    proposal.id, e)
        db.add(AuditLog(owner_id=proposal.owner_id, actor="execution",
                        action="proposal.auto_execution.error", payload={
                            "proposal_id": proposal.id, "error": str(e)[:2000]}))
        db.commit()
        return {"proposal_id": proposal.id, "mode": "auto", "confirmed": 0,
                "failed": str(e)[:500], "status": "failed",
                "wallet": row.address}


def leg_summary(rows: list[ExecutionLeg]) -> list[dict]:
    out = []
    for r in rows:
        out.append({
            "id": r.id, "symbol": r.symbol, "side": r.side, "book": r.book,
            "from_token": r.from_token, "to_token": r.to_token,
            "from_amount_base_units": r.from_amount_base_units,
            "notional_usd_estimate": r.notional_usd_estimate,
            "status": r.status, "tx_hash": r.tx_hash,
            "created_at": r.created_at.astimezone(timezone.utc).isoformat()
                          if r.created_at else None,
        })
    return out
