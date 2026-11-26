"""Structured bull/bear debate over the six validated agent reports.

Deterministic by design: both advocates argue only from reports the runner
actually produced. Fixed rules, identical on every replay:

- Evidence pool: bullish reports back the bull, bearish reports back the
  bear; neutral and no_view reports are undecided weight. Item weight is
  confidence x data-quality factor (state.report_weight).
- Round 1: each side opens with all of its evidence.
- Rounds 2-3: each side may challenge the opponent's weakest item (combined
  weight < 0.5); a valid challenge halves that item's scoring weight. With
  no weak item left to challenge, the side rests.
- Shares are recomputed after every turn; the debate ends early once both
  sides have rested, and never runs more than 3 rounds.
"""

from .state import (
    MAX_ROUNDS,
    AgentName,
    AgentReport,
    DebateRecord,
    DebateRound,
    DebateTurn,
    EvidenceItem,
    Scores,
    report_weight,
)

WEAK_WEIGHT = 0.5  # an item below this combined weight can be challenged
CHALLENGE_DISCOUNT = 0.5  # a valid challenge halves the item's scoring weight

SIDES = ("bull", "bear")


def _claim(report: AgentReport) -> str:
    text = report.findings[0] if report.findings else report.summary
    return text if len(text) <= 160 else text[:157] + "..."


def _shares(reports: list[AgentReport], weights: dict[AgentName, float]) -> Scores:
    total = sum(
        weights[r.agent] for r in reports if r.stance in ("bullish", "bearish", "neutral")
    )
    if total <= 0:
        return Scores(bull_share=0.0, bear_share=0.0, neutral_share=0.0)
    bull = sum(weights[r.agent] for r in reports if r.stance == "bullish")
    bear = sum(weights[r.agent] for r in reports if r.stance == "bearish")
    f = lambda x: round(x / total, 4)
    return Scores(bull_share=f(bull), bear_share=f(bear), neutral_share=f(total - bull - bear))


def _statement(side: str, action: str, items: list[EvidenceItem],
               challenged: EvidenceItem | None) -> str:
    combined = round(sum(i.weight for i in items), 4)
    if action == "opening":
        if not items:
            return f"{side.capitalize()} opens with no evidence: no {'bullish' if side == 'bull' else 'bearish'} report supports this side."
        strongest = items[0]
        return (
            f"{side.capitalize()} opens with {len(items)} evidence item(s), combined weight {combined:.2f}. "
            f"Strongest: {strongest.agent} ({strongest.data_quality}) — {strongest.claim}"
        )
    if action == "challenge" and challenged is not None:
        return (
            f"{side.capitalize()} challenges {challenged.agent} evidence "
            f"(combined weight {challenged.weight:.2f} < {WEAK_WEIGHT}, {challenged.data_quality}): "
            f"weakly sourced or low confidence — scoring weight discounted "
            f"{CHALLENGE_DISCOUNT:.0%} to {round(challenged.weight * CHALLENGE_DISCOUNT, 4):.2f}."
        )
    return f"{side.capitalize()} rests: no opponent evidence item is weak enough to challenge."


def run_debate(reports: dict[AgentName, AgentReport]) -> DebateRecord:
    values = list(reports.values())
    pool: dict[str, list[EvidenceItem]] = {"bull": [], "bear": []}
    for r in values:
        if r.stance in ("bullish", "bearish"):
            pool["bull" if r.stance == "bullish" else "bear"].append(
                EvidenceItem(
                    agent=r.agent,
                    claim=_claim(r),
                    weight=report_weight(r),
                    data_quality=r.data_quality,
                )
            )
    for side in SIDES:
        pool[side].sort(key=lambda i: (-i.weight, i.agent))

    discounted: dict[AgentName, float] = {}

    def cur(i: EvidenceItem) -> float:
        return discounted.get(i.agent, i.weight)

    original = {a: 0.0 for a in set(i.agent for side in SIDES for i in pool[side])
                | {r.agent for r in values if r.stance in ("bullish", "bearish", "neutral")}}
    for side in SIDES:
        for i in pool[side]:
            original[i.agent] = i.weight

    def shares() -> Scores:
        return _shares(values, {a: discounted.get(a, w) for a, w in original.items()})

    rounds: list[DebateRound] = []
    for rnd in range(1, MAX_ROUNDS + 1):
        turns: dict[str, DebateTurn] = {}
        for side in SIDES:
            opponent = "bear" if side == "bull" else "bull"
            opp_items = pool[opponent]
            if rnd == 1:
                mine = pool[side]
                turn = DebateTurn(
                    side=side, action="opening", challenged_agent=None,
                    statement=_statement(side, "opening", mine, None),
                    evidence=[i.model_copy() for i in mine],
                    score_after=shares(),
                )
            else:
                weak = min(
                    (i for i in opp_items if cur(i) < WEAK_WEIGHT),
                    key=lambda i: (cur(i), i.agent),
                    default=None,
                )
                if weak is None:
                    turn = DebateTurn(
                        side=side, action="rest", challenged_agent=None,
                        statement=_statement(side, "rest", pool[side], None),
                        evidence=[],
                        score_after=shares(),
                    )
                else:
                    discounted[weak.agent] = round(cur(weak) * CHALLENGE_DISCOUNT, 4)
                    challenged = weak.model_copy(update={"discounted": True})
                    turn = DebateTurn(
                        side=side, action="challenge", challenged_agent=weak.agent,
                        statement=_statement(side, "challenge", pool[side], weak),
                        evidence=[challenged],
                        score_after=shares(),
                    )
            turns[side] = turn
        rounds.append(DebateRound(round=rnd, bull=turns["bull"], bear=turns["bear"]))
        if turns["bull"].action == "rest" and turns["bear"].action == "rest":
            break

    final = rounds[-1].bull.score_after if rounds else shares()
    if final.bull_share >= 0.6:
        outcome = "bull_favored"
    elif final.bear_share >= 0.6:
        outcome = "bear_favored"
    else:
        outcome = "contested"
    summary = (
        f"{len(rounds)} round(s): bull {final.bull_share:.0%} / bear {final.bear_share:.0%} / "
        f"undecided {final.neutral_share:.0%} of evidence weight — {outcome}."
    )
    return DebateRecord(rounds=rounds, scores=final, outcome=outcome, summary=summary)
