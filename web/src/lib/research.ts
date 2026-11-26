import { apiFetch } from "./api";

export type DataQuality = "live" | "snapshot" | "stale" | "unavailable";
export type Stance = "bullish" | "bearish" | "neutral" | "no_view";
export type AgentName =
  | "fundamentals"
  | "technical"
  | "liquidity"
  | "valuation"
  | "quant_risk"
  | "contrarian";

export interface SourceRef {
  dataset: string;
  ref: string;
  source_system: string;
  fetched_at: string | null;
}

export interface AgentReport {
  agent: AgentName;
  mode: "deterministic" | "llm";
  stance: Stance;
  confidence: number;
  data_quality: DataQuality;
  summary: string;
  findings: string[];
  metrics: Record<string, number | string | null>;
  sources: SourceRef[];
  model: string | null;
  created_at: string | null;
}

export interface RunSummary {
  run_id: number;
  symbol: string;
  asset_address: string;
  status: string;
  updated_at: string | null;
  agents_done: number;
}

export interface EvidenceItem {
  agent: AgentName;
  claim: string;
  weight: number;
  data_quality: DataQuality;
  discounted: boolean;
}

export interface DebateScores {
  bull_share: number;
  bear_share: number;
  neutral_share: number;
}

export interface DebateTurn {
  side: "bull" | "bear";
  action: "opening" | "challenge" | "rest";
  challenged_agent: AgentName | null;
  statement: string;
  evidence: EvidenceItem[];
  score_after: DebateScores;
}

export interface DebateRound {
  round: number;
  bull: DebateTurn;
  bear: DebateTurn;
}

export interface DebateRecord {
  rounds: DebateRound[];
  scores: DebateScores;
  outcome: "bull_favored" | "bear_favored" | "contested";
  mode: "deterministic";
  summary: string;
}

export interface RiskCheck {
  name: string;
  status: "pass" | "warn" | "fail" | "skip";
  detail: string;
  metric: number | null;
  threshold: number | null;
}

export interface RiskReport {
  checks: RiskCheck[];
  overall: "pass" | "warn" | "fail";
  blocked: boolean;
  sources: SourceRef[];
}

export interface DecisionRecord {
  verdict: Stance;
  action: "monitor" | "blocked";
  confidence: number;
  score: number;
  effective_evidence: number;
  rationale: EvidenceItem[];
  dissent: EvidenceItem[];
  risk_blockers: string[];
  debate_outcome: string | null;
  summary: string;
  mode: "deterministic";
  decision_id: number | null;
  created_at: string | null;
}

export interface RunDetail {
  run_id: number;
  asset_address: string;
  symbol: string;
  status: string;
  created_at: string;
  updated_at: string | null;
  reports: AgentReport[];
  debate: DebateRecord | null;
  risk: RiskReport | null;
  decision: DecisionRecord | null;
  completed_stages: string[];
  error: string | null;
}

export function listDecisions(): Promise<
  {
    id: number;
    run_id: number;
    symbol: string | null;
    asset_address: string;
    verdict: string;
    action: string;
    confidence: number;
    score: number;
    risk_blockers: string[];
    created_at: string | null;
  }[]
> {
  return apiFetch("/api/decisions");
}

export const AGENT_LABELS: Record<AgentName, string> = {
  fundamentals: "Fundamentals",
  technical: "Technical",
  liquidity: "Liquidity",
  valuation: "Valuation",
  quant_risk: "Quant Risk",
  contrarian: "Contrarian",
};

export const QUALITY_STYLE: Record<DataQuality, string> = {
  live: "border-accent/40 bg-accent/10 text-accent",
  snapshot: "border-border bg-surface-2 text-muted",
  stale: "border-warn/40 bg-warn/10 text-warn",
  unavailable: "border-warn/40 bg-warn/10 text-warn",
};

export const STANCE_LABEL: Record<Stance, string> = {
  bullish: "Bullish",
  bearish: "Bearish",
  neutral: "Neutral",
  no_view: "No view",
};

export function listRuns(): Promise<RunSummary[]> {
  return apiFetch<RunSummary[]>("/api/research/runs");
}

export function getRun(runId: number): Promise<RunDetail> {
  return apiFetch<RunDetail>(`/api/research/runs/${runId}`);
}

export function startRun(address: string): Promise<RunDetail> {
  return apiFetch<RunDetail>(`/api/research/runs/${address}`, { method: "POST" });
}

export function listAssets(): Promise<
  { contract_address: string; symbol: string; name: string }[]
> {
  return apiFetch("/api/assets");
}
