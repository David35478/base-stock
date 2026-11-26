"""Chief Investment Officer: evidence-weighted verdict over the debate.

Deterministic rules, identical on every replay:
- The CIO scores each report by confidence x data quality (the same weight the
  debate used, with challenge discounts applied).
- Score = (weighted bullish - weighted bearish) / total decided weight.
- Verdict is bearish when score <= -0.25, bullish when >= +0.25, otherwise
  neutral ("monitor").
- If the Risk Manager blocked, the action is "blocked" and the verdict is
  recorded as blocked regardless of score, with the failing checks named.
- Rationale cites the evidence that moved the score the most; dissent lists
  weighted evidence against the verdict.
"""

from .state import (
    DecisionRecord,
    EvidenceItem,
    Stance,
    Scores,
    DebateRecord,
    RiskReport,
    AgentReport,
    AgentName,
    report_weight,
)

BULL_THRESHOLD = 0.25
BEAR_THRESHOLD = -0.25


def run_cio(reports: dict[AgentName, AgentReport], debate: DebateRecord,
            risk: RiskReport) -> DecisionRecord:
    final: Scores = debate.scores
    score = round(final.bull_share - final.bear_share, 4)

    if risk.blocked:
        verdict: Stance = "no_view"
        action = "blocked"
    elif score >= BULL_THRESHOLD:
        verdict, action = "bullish", "monitor"
    elif score <= BEAR_THRESHOLD:
        verdict, action = "bearish", "monitor"
    else:
        verdict, action = "neutral", "monitor"

    decided = final.bull_share + final.bear_share
    confidence = round(abs(score) * decided, 4)

    # Evidence pool across both sides, ranked by effective weight.
    items: list[EvidenceItem] = []
    for rnd in debate.rounds:
        for turn in (rnd.bull, rnd.bear):
            for i in turn.evidence:
                if i.agent not in {x.agent for x in items}:
                    items.append(i)
    items.sort(key=lambda i: (-i.weight, i.agent))

    support_side = "bull" if verdict == "bullish" else "bear" if verdict == "bearish" else None
    if support_side:
        rationale = [i for i in items if i.agent in _side_agents(reports, support_side)]
        dissent = [i for i in items if i.agent not in _side_agents(reports, support_side)]
    else:
        rationale, dissent = [], []
    rationale, dissent = rationale[:4], dissent[:4]

    blockers = [c.name for c in risk.checks if c.status == "fail"]
    if action == "blocked":
        summary = (
            f"Decision blocked by the Risk Manager: {', '.join(blockers) or 'risk check failed'}. "
            f"No rebalancing proposal is emitted."
        )
    elif verdict == "no_view":
        summary = "No view: evidence is insufficient to take a stance."
    else:
        summary = (
            f"{verdict.capitalize()} on {score:+.2f} evidence-weighted score "
            f"(bull {final.bull_share:.0%} vs bear {final.bear_share:.0%}); "
            f"effective evidence {confidence:.2f} — propose monitoring, no execution."
        )

    return DecisionRecord(
        verdict=verdict if verdict != "no_view" else "no_view",
        action=action,
        confidence=confidence,
        score=score,
        effective_evidence=round(decided, 4),
        rationale=rationale,
        dissent=dissent,
        risk_blockers=blockers,
        debate_outcome=debate.outcome,
        summary=summary,
        decision_id=None,
        created_at=None,
    )


def _side_agents(reports: dict[AgentName, AgentReport], side: str) -> set[AgentName]:
    wanted = "bullish" if side == "bull" else "bearish"
    return {n for n, r in reports.items() if r.stance == wanted}
