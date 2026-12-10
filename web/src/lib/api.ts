export const API_BASE = ""; // same-origin: /api/* is proxied to the FastAPI service

export interface Asset {
  contract_address: string;
  symbol: string;
  name: string;
  decimals: number;
  icon_url: string | null;
  isin: string | null;
  description: string | null;
  total_supply: number | null;
  chain: string;
  source: string;
  fetched_at: string;
}

export interface Holding {
  id: number;
  book: string;
  asset_address: string | null;
  symbol: string | null;
  quantity: number;
  label: string;
  reference_price: number | null;
  price_source: string | null;
  value_usd: number | null;
}

export interface Portfolio {
  label: string;
  total_value_usd: number;
  unpriced_positions: number;
  allocation_usd: Record<string, number>;
  weights: Record<string, number>;
  holdings: Holding[];
}

const KEY_STORAGE = "base-stock-key";
let keyPromise: Promise<string | null> | null = null;

// There is no shared demo book: the dashboard mints one personal key per
// browser on first use and keeps it in localStorage, so each visitor gets an
// isolated SIMULATED book.
function personalKey(): Promise<string | null> {
  if (keyPromise) return keyPromise;
  keyPromise = (async () => {
    const saved = localStorage.getItem(KEY_STORAGE);
    if (saved) return saved;
    try {
      const res = await fetch(`${API_BASE}/api/keys`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label: "web dashboard" }),
      });
      if (!res.ok) return null;
      const key = (await res.json()).api_key as string;
      localStorage.setItem(KEY_STORAGE, key);
      return key;
    } catch {
      return null;
    }
  })();
  return keyPromise;
}

export async function authHeaders(): Promise<Record<string, string>> {
  if (typeof window === "undefined") return {};
  const key = await personalKey();
  return key ? { Authorization: `Bearer ${key}` } : {};
}

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { cache: "no-store", ...init });
  if (!res.ok) {
    throw new ApiError(res.status, `${res.status} ${res.statusText}: ${path}`);
  }
  return res.json() as Promise<T>;
}

export function ageOf(fetchedAt: string): string {
  const s = Math.max(0, (Date.now() - new Date(fetchedAt).getTime()) / 1000);
  if (s < 90) return `${Math.round(s)}s ago`;
  if (s < 5400) return `${Math.round(s / 60)}m ago`;
  if (s < 172800) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}

export function usd(v: number | null | undefined): string {
  if (v == null) return "—";
  return v.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 });
}

export function pct(v: number): string {
  return `${(v * 100).toFixed(1)}%`;
}
