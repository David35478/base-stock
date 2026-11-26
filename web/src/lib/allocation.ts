import { apiFetch } from "./api";

export interface DriftRow {
  book: string;
  symbol: string;
  weight: number;
  target: number | null;
  gap: number | null;
  drifted: boolean;
  note: string | null;
}

export interface OrderRow {
  book: string;
  symbol: string | null;
  asset_address: string | null;
  side: "buy" | "sell";
  quantity: number;
  notional_usd: number;
  est_impact_bps: number;
  reason: string;
}

export interface TradePlan {
  orders: OrderRow[];
  net_cash_usd?: number;
  skipped?: { symbol: string; gap_usd: number; reason: string }[];
  note?: string;
  post?: { note: string } | null;
  sources?: string[];
}

export interface ProposalSummary {
  id: number;
  status: string;
  orders: number;
  net_cash_usd: number | null;
  created_at: string | null;
  decided_at: string | null;
}

export function getDrift(): Promise<{ drift: DriftRow[]; band: number }> {
  return apiFetch("/api/allocation/drift");
}

export function getPlan(): Promise<TradePlan> {
  return apiFetch("/api/allocation/plan");
}

export function listProposals(): Promise<ProposalSummary[]> {
  return apiFetch("/api/proposals");
}

export function createProposal(): Promise<{ id: number; orders: OrderRow[] }> {
  return apiFetch("/api/proposals", { method: "POST" });
}

export function approveProposal(id: number): Promise<{ id: number; status: string }> {
  return apiFetch(`/api/proposals/${id}/approve`, { method: "POST" });
}

export function rejectProposal(id: number): Promise<{ id: number; status: string }> {
  return apiFetch(`/api/proposals/${id}/reject`, { method: "POST" });
}
