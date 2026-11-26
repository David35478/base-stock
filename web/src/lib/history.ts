import { apiFetch } from "./api";

export interface HistoryEvent {
  kind: "cio_decision" | "rebalance_proposal" | "audit";
  id: number;
  created_at: string | null;
  // cio_decision
  run_id?: number;
  symbol?: string | null;
  verdict?: string;
  action?: string;
  score?: number;
  confidence?: number;
  risk_blockers?: string[];
  // proposal
  status?: string;
  orders?: number;
  net_cash_usd?: number | null;
  decided_at?: string | null;
  // audit
  actor?: string;
  audit_action?: string;
  payload?: Record<string, unknown>;
}

export interface AgentStat {
  agent: string;
  reports: number;
  stances: { bullish: number; bearish: number; neutral: number; no_view: number };
  avg_confidence: number;
  quality: { live: number; snapshot: number; stale: number; unavailable: number };
}

export interface Health {
  status: "ok" | "degraded";
  database: boolean;
  agent_runs: number;
  agent_runs_failed: number;
  last_decision_at: string | null;
  time: string;
}

export function getHistory(): Promise<HistoryEvent[]> {
  return apiFetch("/api/history");
}

export function getAgentActivity(): Promise<AgentStat[]> {
  return apiFetch("/api/agents/activity");
}

export function getHealth(): Promise<Health> {
  return apiFetch("/api/health");
}
