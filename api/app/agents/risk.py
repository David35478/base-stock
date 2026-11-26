"""Portfolio-level Risk Manager: deterministic checks, never an opinion.

The Risk Manager runs after the debate, on the whole demo portfolio (not just
the asset under research) plus the tradable-universe snapshot. Every check is
a fixed threshold rule over computed metrics; missing inputs produce a skip
with a reason, never an invented number.
"""

from .. import calc
from .state import RiskCheck, RiskReport, SourceRef

MAX_WEIGHT_FAIL = 0.50  # single non-cash position above this fails
MAX_WEIGHT_WARN = 0.35
CASH_BUFFER_WARN = 0.05  # cash share of the book below this warns
LIQUIDITY_WARN_USD = 250_000.0  # research asset pool depth below this warns
LIQUIDITY_FAIL_USD = 50_000.0

HOLDINGS_SOURCE = SourceRef(
    dataset="holdings_db", ref="demo_portfolio", source_system="internal_db"
)
UNIVERSE_SOURCE = SourceRef(
    dataset="universe_snapshot", ref="tradable_universe", source_system="discovery"
)


def run_risk(positions: list[calc.Position], universe_rows: list[dict] | None) -> RiskReport:
    checks: list[RiskCheck] = []
    sources = [HOLDINGS_SOURCE]

    priced = [(p, v) for p in positions if (v := calc.position_value(p)) is not None]
    unpriced = len(positions) - len(priced)
    total = sum(v for _, v in priced)

    if total <= 0:
        skip = RiskCheck(
            name="pricing_coverage", status="skip",
            detail="no priced positions; portfolio-level risk cannot be computed",
        )
        return RiskReport(
            checks=[skip, RiskCheck(name="max_single_weight", status="skip",
                                    detail="no priced positions"),
                    RiskCheck(name="cash_buffer", status="skip", detail="no priced positions")],
            overall="pass", blocked=False, sources=sources,
        )

    checks.append(RiskCheck(
        name="pricing_coverage",
        status="fail" if unpriced else "pass",
        detail=(f"{unpriced} unpriced position(s): portfolio risk is computed on priced "
                f"value only and the decision is blocked until every position has a price"
                if unpriced else "every position has a reference price"),
        metric=float(unpriced), threshold=0.0,
    ))

    asset_weights: dict[str, float] = {}
    for p, v in priced:
        if p.asset_address:
            asset_weights[p.symbol or p.asset_address] = (
                asset_weights.get(p.symbol or p.asset_address, 0.0) + v / total
            )
    if asset_weights:
        top_sym, top_w = max(asset_weights.items(), key=lambda kv: (kv[1], kv[0]))
        status = "fail" if top_w > MAX_WEIGHT_FAIL else ("warn" if top_w > MAX_WEIGHT_WARN else "pass")
        checks.append(RiskCheck(
            name="max_single_weight", status=status,
            detail=f"largest single position {top_sym} at {top_w:.1%} of the priced book",
            metric=round(top_w, 4), threshold=MAX_WEIGHT_FAIL,
        ))

    cash_w = sum(v for p, v in priced if p.book == "cash") / total
    checks.append(RiskCheck(
        name="cash_buffer",
        status="warn" if cash_w < CASH_BUFFER_WARN else "pass",
        detail=f"cash is {cash_w:.1%} of the priced book"
        + (" — thin buffer" if cash_w < CASH_BUFFER_WARN else ""),
        metric=round(cash_w, 4), threshold=CASH_BUFFER_WARN,
    ))

    if universe_rows is None:
        checks.append(RiskCheck(
            name="research_asset_liquidity", status="skip",
            detail="universe snapshot not loaded; pool depth unknown",
        ))
    else:
        sources.append(UNIVERSE_SOURCE)
        rows = {r["address"].lower(): r for r in universe_rows
                if isinstance(r, dict) and r.get("address")}
        # positions carry addresses; match case-insensitively
        liquidities = [rows[p.asset_address.lower()]["pool_liquidity_usd"]
                       for p, _ in priced
                       if p.asset_address and p.asset_address.lower() in rows
                       and isinstance(rows[p.asset_address.lower()].get("pool_liquidity_usd"), (int, float))]
        if not liquidities:
            checks.append(RiskCheck(
                name="research_asset_liquidity", status="skip",
                detail="no priced position is in the tradable universe snapshot",
            ))
        else:
            depth = min(liquidities)
            status = ("fail" if depth < LIQUIDITY_FAIL_USD
                      else "warn" if depth < LIQUIDITY_WARN_USD else "pass")
            checks.append(RiskCheck(
                name="research_asset_liquidity", status=status,
                detail=f"thinnest Aerodrome pool depth among held universe assets: "
                       f"${depth:,.0f}",
                metric=float(depth), threshold=LIQUIDITY_WARN_USD,
            ))

    failed = any(c.status == "fail" for c in checks)
    warned = any(c.status == "warn" for c in checks)
    return RiskReport(
        checks=checks,
        overall="fail" if failed else ("warn" if warned else "pass"),
        blocked=failed,
        sources=sources,
    )
