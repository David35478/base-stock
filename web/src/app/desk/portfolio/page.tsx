"use client";

import { useState } from "react";
import { ErrorBox, Skeleton, useApi } from "../components";
import { authHeaders, pct, usd, type Holding, type Portfolio } from "@/lib/api";

const API = ""; // same-origin: proxied to the FastAPI service by /api/[...path]

const EMPTY_PORTFOLIO: Portfolio = {
  label: "SIMULATED",
  total_value_usd: 0,
  unpriced_positions: 0,
  allocation_usd: {},
  weights: {},
  holdings: [],
};

export default function PortfolioPage() {
  const [refreshKey, setRefreshKey] = useState(0);
  const { data, error, loading } = useApi<Portfolio>("/api/portfolio", refreshKey);
  const pf = data ?? EMPTY_PORTFOLIO;
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [syncError, setSyncError] = useState<string | null>(null);

  async function syncWallet() {
    setBusy(true);
    setNotice(null);
    setSyncError(null);
    try {
      const res = await fetch(`${API}/api/wallet/sync`,
        { method: "POST", headers: await authHeaders() });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail ?? String(res.status));
      }
      setNotice("Balances synced from your Base wallet.");
      setRefreshKey((k) => k + 1);
    } catch (e) {
      setSyncError(e instanceof Error ? e.message : "sync failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <header>
        <p className="text-[10px] uppercase tracking-widest text-muted">
          Portfolio · {pf.label}
        </p>
        <h1 className="mt-1 text-2xl font-bold tracking-tight text-heading">
          Strategic &amp; tactical books
        </h1>
        <p className="mt-1 text-xs text-muted">
          {pf?.label ?? "SIMULATED"} — holdings come from your connected Base wallet;
          values use labeled reference prices.
        </p>
      </header>

      {error ? <ErrorBox message={error} onRetry={() => setRefreshKey((k) => k + 1)} />
        : loading ? <Skeleton rows={6} /> : (
        <>
          <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {(["strategic", "tactical", "cash"] as const).map((b) => (
              <div key={b} className="rounded-md border border-border bg-surface p-4 shadow-1">
                <p className="text-[10px] uppercase tracking-wider text-muted">{b}</p>
                <p className="mt-1 text-lg font-bold tabular-nums text-heading">
                  {pct(pf.weights[b] ?? 0)}
                </p>
                <p className="text-[11px] text-muted">{usd(pf.allocation_usd[b])}</p>
              </div>
            ))}
            <div className="rounded-md border border-border bg-surface p-4 shadow-1">
              <p className="text-[10px] uppercase tracking-wider text-muted">Total</p>
              <p className="mt-1 text-lg font-bold tabular-nums text-accent">
                {usd(pf.total_value_usd)}
              </p>
              <p className="text-[11px] text-muted">
                {pf.unpriced_positions} unpriced position{pf.unpriced_positions === 1 ? "" : "s"}
              </p>
            </div>
          </section>

          <section className="overflow-x-auto rounded-md border border-border bg-surface shadow-1">
            <table className="w-full text-left text-xs">
              <thead className="text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2">Book</th>
                  <th className="px-3 py-2">Symbol</th>
                  <th className="px-3 py-2 text-right">Quantity</th>
                  <th className="px-3 py-2 text-right">Value</th>
                </tr>
              </thead>
              <tbody>
                {pf.holdings.length === 0 ? (
                  <tr className="border-t border-border/60">
                    <td colSpan={4} className="px-3 py-6 text-center text-muted">
                      No holdings yet — connect your wallet and sync on-chain balances.
                    </td>
                  </tr>
                ) : null}
                {pf.holdings.map((h: Holding) => (
                  <tr key={h.id} className="border-t border-border/60">
                    <td className="px-3 py-2 capitalize">{h.book}</td>
                    <td className="px-3 py-2 text-heading">{h.symbol ?? "USDC"}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{h.quantity.toLocaleString()}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{usd(h.value_usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section className="rounded-md border border-border bg-surface p-4 shadow-1">
            <h2 className="text-sm font-bold text-heading">Balances</h2>
            <p className="mt-1 text-xs text-muted">
              The chain is the source of truth. Sync to replace the tracked book with
              your live Base wallet balances.
            </p>
            {notice ? <p className="mt-2 text-xs text-accent">{notice}</p> : null}
            {syncError ? <p className="mt-2 text-xs text-danger">{syncError}</p> : null}
            <button
              onClick={syncWallet}
              disabled={busy}
              className="mt-3 min-h-11 rounded-sm bg-accent px-4 text-xs font-bold text-bg hover:opacity-90 active:translate-y-px disabled:opacity-40"
            >
              {busy ? "Syncing…" : "Sync from wallet"}
            </button>
          </section>
        </>
      )}
    </div>
  );
}
