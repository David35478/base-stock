"""Typed agent state and report schemas.

Every agent output is a Pydantic model, validated before it is stored.
Sources always point at datasets the runner actually loaded, with the
fetched_at timestamp of that dataset — never invented by an agent.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

DataQuality = Literal["live", "snapshot", "stale", "unavailable"]
Stance = Literal["bullish", "bearish", "neutral", "no_view"]
AgentName = Literal[
    "fundamentals", "technical", "liquidity", "valuation", "quant_risk", "contrarian"
]
RunStatus = Literal["running", "complete", "failed"]
AgentMode = Literal["deterministic", "llm"]


class SourceRef(BaseModel):
    """One grounded source: what was read, from where, when it was fetched."""

    dataset: str  # e.g. "assets_db", "universe_snapshot", "pools_snapshot"
    ref: str  # dataset-specific identifier (address, symbol, path)
    source_system: str  # "coinbase_api" | "discovery_snapshot" | ...
    fetched_at: datetime | None = None

    @field_validator("ref", "source_system")
    @classmethod
    def non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("source fields must be non-empty")
        return v


class AgentReport(BaseModel):
    agent: AgentName
    mode: AgentMode
    stance: Stance
    confidence: float = Field(ge=0.0, le=1.0)
    data_quality: DataQuality
    summary: str
    findings: list[str]
    metrics: dict[str, float | int | str | None] = Field(default_factory=dict)
    sources: list[SourceRef] = Field(default_factory=list)
    model: str | None = None  # LLM model name when mode == "llm"
    created_at: datetime | None = None

    @field_validator("summary")
    @classmethod
    def summary_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("summary must not be blank")
        return v


class ResearchState(BaseModel):
    """Checkpointed state of one research run. Serialized to the DB after each node."""

    run_id: int
    asset_address: str
    symbol: str
    status: RunStatus
    completed_nodes: list[AgentName] = Field(default_factory=list)
    reports: dict[AgentName, AgentReport] = Field(default_factory=dict)
    debate: "DebateRecord | None" = None
    risk: "RiskReport | None" = None
    decision: "DecisionRecord | None" = None
    completed_stages: list[Literal["debate", "risk", "cio"]] = Field(default_factory=list)
    error: str | None = None
    updated_at: datetime | None = None


# ---------- Phase 3: debate, risk, CIO decision ----------

MAX_ROUNDS = 3  # debate hard cap

QUALITY_WEIGHT: dict[DataQuality, float] = {
    "live": 1.0,
    "snapshot": 0.6,
    "stale": 0.3,
    "unavailable": 0.0,
}


def report_weight(report: AgentReport) -> float:
    """Evidence weight of one report: confidence scaled by data quality."""
    return round(report.confidence * QUALITY_WEIGHT[report.data_quality], 4)


class EvidenceItem(BaseModel):
    """One cited piece of evidence inside a debate turn or CIO rationale."""

    agent: AgentName
    claim: str
    weight: float = Field(ge=0.0)
    data_quality: DataQuality
    discounted: bool = False  # True once an opponent challenge halved its weight


class Scores(BaseModel):
    bull_share: float
    bear_share: float
    neutral_share: float


class DebateTurn(BaseModel):
    side: Literal["bull", "bear"]
    action: Literal["opening", "challenge", "rest"]
    challenged_agent: AgentName | None = None
    statement: str
    evidence: list[EvidenceItem]
    score_after: Scores


class DebateRound(BaseModel):
    round: int
    bull: DebateTurn
    bear: DebateTurn


class DebateRecord(BaseModel):
    rounds: list[DebateRound]
    scores: Scores  # final
    outcome: Literal["bull_favored", "bear_favored", "contested"]
    mode: Literal["deterministic"] = "deterministic"
    summary: str


class RiskCheck(BaseModel):
    name: str
    status: Literal["pass", "warn", "fail", "skip"]
    detail: str
    metric: float | None = None
    threshold: float | None = None


class RiskReport(BaseModel):
    checks: list[RiskCheck]
    overall: Literal["pass", "warn", "fail"]
    blocked: bool  # True when any check failed
    sources: list[SourceRef] = Field(default_factory=list)


class DecisionRecord(BaseModel):
    verdict: Stance
    action: Literal["monitor", "blocked"]
    confidence: float = Field(ge=0.0, le=1.0)
    score: float  # evidence-weighted stance score in [-1, 1]
    effective_evidence: float = Field(ge=0.0)
    rationale: list[EvidenceItem] = Field(default_factory=list)
    dissent: list[EvidenceItem] = Field(default_factory=list)
    risk_blockers: list[str] = Field(default_factory=list)
    debate_outcome: str | None = None
    summary: str
    mode: Literal["deterministic"] = "deterministic"
    decision_id: int | None = None
    created_at: datetime | None = None


NODES: list[AgentName] = [
    "fundamentals",
    "technical",
    "liquidity",
    "valuation",
    "quant_risk",
    "contrarian",
]
