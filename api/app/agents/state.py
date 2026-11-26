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
    error: str | None = None
    updated_at: datetime | None = None


NODES: list[AgentName] = [
    "fundamentals",
    "technical",
    "liquidity",
    "valuation",
    "quant_risk",
    "contrarian",
]
