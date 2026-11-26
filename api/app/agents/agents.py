"""The six research agents.

Every agent is a pure function of a ResearchContext and returns a validated
AgentReport. Metrics and stance come from deterministic Python over the loaded
datasets; an LLM (when configured) may only rewrite the prose. An agent with no
usable data reports data_quality="unavailable", stance="no_view" and makes no
claims — it never fills gaps with invented numbers or sources.
"""

from .data import ResearchContext
from .llm import get_provider, llm_narrative
from .state import AgentReport

_provider = None


def _finish(base: dict) -> AgentReport:
    """Optionally let the LLM rewrite prose; metrics/stance stay deterministic."""
    global _provider
    if _provider is None:
        _provider = get_provider()
    mode, model = "deterministic", None
    narrative = llm_narrative(_provider, base["agent"], base["metrics"], base["data_quality"])
    if narrative is not None:
        mode, model = "llm", _provider.model
        base["summary"] = narrative["summary"].strip()
        base["findings"] = [str(f) for f in narrative["findings"]][:6]
    base["mode"] = mode
    base["model"] = model
    return AgentReport(**base)


def _unavailable(agent: str, note: str) -> AgentReport:
    return AgentReport(
        agent=agent,
        mode="deterministic",
        stance="no_view",
        confidence=0.0,
        data_quality="unavailable",
        summary=note,
        findings=[note],
    )


def fundamentals(ctx: ResearchContext) -> AgentReport:
    ds = ctx.datasets["assets_db"]
    if ds.quality == "unavailable" or not ds.payload:
        return _unavailable("fundamentals", "No asset metadata loaded; no view formed.")
    p = ds.payload
    metrics = {
        "total_supply": p.get("total_supply"),
        "decimals": p.get("decimals"),
        "chain": p.get("chain"),
        "has_description": bool(p.get("description")),
        "has_isin": bool(p.get("isin")),
    }
    gaps = [k for k in ("description", "isin") if not p.get(k)]
    findings = [
        f"{p.get('name')} ({p.get('symbol')}), a Coinbase-issued tokenized stock "
        f"on {p.get('chain')}. Token is identified by address {ctx.address}.",
        f"Metadata completeness: ISIN {'present' if p.get('isin') else 'missing'}, "
        f"description {'present' if p.get('description') else 'missing'}.",
    ]
    if gaps:
        findings.append(
            "Metadata is mutable and partially missing — verify identity against the "
            "live Coinbase API before relying on this record."
        )
    return _finish(
        {
            "agent": "fundamentals",
            "stance": "neutral",
            "confidence": 0.9 if not gaps else 0.6,
            "data_quality": ds.quality,
            "summary": (
                f"Corporate identity record for {p.get('symbol')}: "
                f"{'complete' if not gaps else 'missing ' + ' and '.join(gaps) + ' field(s)'} "
                f"as of {ds.fetched_at}."
            ),
            "findings": findings,
            "metrics": metrics,
            "sources": ctx.cite("assets_db"),
        }
    )


def _market_metrics(ctx: ResearchContext) -> dict | None:
    ds = ctx.datasets["universe_snapshot"]
    if ds.quality == "unavailable" or not ds.payload:
        return None
    p = ds.payload
    if p.get("dex_price") is None:
        return None
    return {
        "dex_price": p["dex_price"],
        "vol24h_usd": p.get("vol24h"),
        "txns24h": p.get("txns24h"),
        "pool_liquidity_usd": p.get("pool_liquidity_usd"),
        "total_supply": p.get("total_supply"),
    }


def technical(ctx: ResearchContext) -> AgentReport:
    m = _market_metrics(ctx)
    if m is None:
        return _unavailable(
            "technical", "No DEX market snapshot for this address; no technical view."
        )
    vol = m["vol24h_usd"] or 0.0
    txns = m["txns24h"] or 0
    avg_trade = vol / txns if txns else None
    turnover = (
        vol / (m["total_supply"] * m["dex_price"]) * 100
        if m["total_supply"] and m["dex_price"]
        else None
    )
    findings = [
        f"Last snapshot price ${m['dex_price']:.2f} with ${vol:,.0f} of 24h DEX volume "
        f"across {txns:,} transactions.",
    ]
    if avg_trade:
        findings.append(f"Average trade size ${avg_trade:,.0f}.")
    if turnover is not None:
        findings.append(f"24h turnover ≈ {turnover:.2f}% of circulating token cap.")
    stance = "neutral"
    if turnover is not None and turnover > 15:
        stance = "neutral"
        findings.append("Turnover is elevated relative to token cap — price discovery is active.")
    return _finish(
        {
            "agent": "technical",
            "stance": stance,
            "confidence": 0.55 if avg_trade is None else 0.65,
            "data_quality": ctx.datasets["universe_snapshot"].quality,
            "summary": (
                f"DEX activity for {ctx.symbol}: ${vol:,.0f} 24h volume, "
                f"avg trade ${avg_trade:,.0f}." if avg_trade else
                f"DEX activity for {ctx.symbol}: ${vol:,.0f} 24h volume."
            ),
            "findings": findings,
            "metrics": {
                "dex_price": m["dex_price"],
                "vol24h_usd": m["vol24h_usd"],
                "txns24h": m["txns24h"],
                "avg_trade_usd": round(avg_trade, 2) if avg_trade else None,
                "turnover_pct": round(turnover, 3) if turnover is not None else None,
            },
            "sources": ctx.cite("universe_snapshot"),
        }
    )


def liquidity(ctx: ResearchContext) -> AgentReport:
    m = _market_metrics(ctx)
    if m is None:
        return _unavailable(
            "liquidity", "No pool data for this address; execution cost unassessed."
        )
    liq = m["pool_liquidity_usd"] or 0.0
    price = m["dex_price"]
    # constant-product impact estimate for a $10k buy against the pool's USDC side
    trade = 10_000.0
    if liq > 0 and price:
        pool_tokens = liq / price
        pool_usdc = liq
        exec_price = pool_usdc / max(pool_tokens - trade / price, 1e-9)
        impact_bps = max((exec_price / price - 1) * 10_000, 0.0)
    else:
        impact_bps = None
    findings = [
        f"Primary pool carries ${liq:,.0f} of liquidity.",
    ]
    if impact_bps is not None:
        findings.append(
            f"Estimated price impact of a ${trade:,.0f} market buy: {impact_bps:.1f} bps "
            "(constant-product approximation, snapshot depth)."
        )
        if impact_bps > 100:
            findings.append("Impact above 1% — size trades or route across pools.")
    stance = "no_view" if impact_bps is None else "neutral"
    return _finish(
        {
            "agent": "liquidity",
            "stance": stance,
            "confidence": 0.7 if impact_bps is not None else 0.3,
            "data_quality": ctx.datasets["pools_snapshot"].quality,
            "summary": (
                f"Pool depth ${liq:,.0f}; ~{impact_bps:.1f} bps impact on a "
                f"$10,000 buy." if impact_bps is not None else
                f"Pool depth ${liq:,.0f}; impact not computable."
            ),
            "findings": findings,
            "metrics": {
                "pool_liquidity_usd": m["pool_liquidity_usd"],
                "impact_10k_buy_bps": round(impact_bps, 2) if impact_bps is not None else None,
            },
            "sources": ctx.cite("pools_snapshot"),
        }
    )


def valuation(ctx: ResearchContext) -> AgentReport:
    m = _market_metrics(ctx)
    if m is None or not m["dex_price"]:
        return _unavailable(
            "valuation", "No price data for this address; no valuation view."
        )
    # NAV feed reference is not quoted in the snapshot; the DEX price is the only
    # observable price, so this agent flags that no NAV comparison is available
    # rather than inventing one.
    findings = [
        f"Only observable price is the DEX last-trade price ${m['dex_price']:.2f}.",
        "The NAV feed address is known but its value is not part of the loaded "
        "datasets — no premium/discount is computed rather than approximated.",
    ]
    return _finish(
        {
            "agent": "valuation",
            "stance": "no_view",
            "confidence": 0.4,
            "data_quality": ctx.datasets["universe_snapshot"].quality,
            "summary": (
                f"{ctx.symbol} trades at ${m['dex_price']:.2f} on DEX; NAV comparison "
                "requires a live NAV feed quote not loaded in this run."
            ),
            "findings": findings,
            "metrics": {"dex_price": m["dex_price"], "nav_premium_pct": None},
            "sources": ctx.cite("universe_snapshot"),
        }
    )


def quant_risk(ctx: ResearchContext) -> AgentReport:
    m = _market_metrics(ctx)
    if m is None:
        return _unavailable("quant_risk", "No market data for this address; risk unquantified.")
    liq = m["pool_liquidity_usd"] or 0.0
    vol = m["vol24h_usd"] or 0.0
    # volume-to-liquidity ratio as a flow-risk proxy
    vl_ratio = vol / liq if liq > 0 else None
    risks = []
    if liq < 250_000:
        risks.append("Pool depth below $250k — slippage risk on institutional size.")
    if vl_ratio is not None and vl_ratio > 5:
        risks.append(f"24h volume is {vl_ratio:.1f}x pool liquidity — churn-heavy flow.")
    if not m["txns24h"]:
        risks.append("Zero recent transactions — stale market risk.")
    metrics = {
        "pool_liquidity_usd": m["pool_liquidity_usd"],
        "vol24h_usd": m["vol24h_usd"],
        "volume_to_liquidity": round(vl_ratio, 3) if vl_ratio is not None else None,
        "risk_flags": len(risks),
    }
    return _finish(
        {
            "agent": "quant_risk",
            "stance": "neutral" if risks else "neutral",
            "confidence": 0.6,
            "data_quality": ctx.datasets["universe_snapshot"].quality,
            "summary": (
                f"{len(risks)} quantitative risk flag(s) for {ctx.symbol} from "
                f"liquidity/flow data."
            ),
            "findings": risks or ["No liquidity or flow risk flags from the loaded data."],
            "metrics": metrics,
            "sources": ctx.cite("universe_snapshot") + ctx.cite("pools_snapshot"),
        }
    )


def contrarian(ctx: ResearchContext, other_reports: list[AgentReport]) -> AgentReport:
    """Independent challenge agent: checks the other agents' claims against raw data."""
    m = _market_metrics(ctx)
    if m is None:
        return _unavailable(
            "contrarian",
            "No underlying data to challenge the other agents with; no counter-view.",
        )
    challenges = []
    for r in other_reports:
        if r.agent == "contrarian":
            continue
        # challenge confidence that outruns its data quality
        if r.data_quality in ("snapshot", "stale") and r.confidence > 0.6:
            challenges.append(
                f"{r.agent} states {r.confidence:.0%} confidence from a *snapshot* "
                "dataset — depth and price may be hours old; treat as indicative only."
            )
        if r.agent == "liquidity" and (m["pool_liquidity_usd"] or 0) < 500_000:
            challenges.append(
                "Liquidity impact figures assume constant-product depth from one "
                "snapshot; a large trade or LP withdrawal changes them materially."
            )
        if r.agent == "technical" and (m["txns24h"] or 0) < 500:
            challenges.append(
                "Technical picture rests on thin transaction counts; single wallets "
                "can dominate the tape."
            )
    challenges.append(
        "All six reports describe one asset at one point in time — nothing here "
        "constitutes a thesis about the underlying equity, which no agent can see."
    )
    return _finish(
        {
            "agent": "contrarian",
            "stance": "neutral",
            "confidence": 0.75,
            "data_quality": ctx.datasets["universe_snapshot"].quality,
            "summary": (
                f"Independent challenge: {len(challenges)} point(s) against the other "
                "agents' conclusions."
            ),
            "findings": challenges,
            "metrics": {"challenges": len(challenges)},
            "sources": ctx.cite("universe_snapshot"),
        }
    )


def run_node(name: str, ctx: ResearchContext, reports: dict) -> AgentReport:
    fn = {
        "fundamentals": lambda: fundamentals(ctx),
        "technical": lambda: technical(ctx),
        "liquidity": lambda: liquidity(ctx),
        "valuation": lambda: valuation(ctx),
        "quant_risk": lambda: quant_risk(ctx),
        "contrarian": lambda: contrarian(ctx, list(reports.values())),
    }[name]
    return fn()
