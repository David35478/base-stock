"use client";

import { useEffect, useState } from "react";
import { Skeleton, ErrorBox } from "../components";
import { ageOf, type Asset } from "@/lib/api";

const API = ""; // same-origin: proxied to the FastAPI service by /api/[...path]

export default function MarketsPage() {
  const [search, setSearch] = useState("");
  const [assets, setAssets] = useState<Asset[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  function load() {
    setLoading(true);
    fetch(`${API}/api/assets`, { cache: "no-store" })
      .then(async (r) => {
        if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
        return r.json();
      })
      .then((j: Asset[]) => {
        setAssets(j);
        setError(null);
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "request failed"))
      .finally(() => setLoading(false));
  }

  useEffect(load, []);

  const filtered = (assets ?? []).filter(
    (a) =>
      a.symbol.toLowerCase().includes(search.toLowerCase()) ||
      a.name.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-4">
      <header>
        <p className="text-[10px] uppercase tracking-widest text-muted">Markets · Base</p>
        <h1 className="mt-1 text-2xl font-bold tracking-tight text-heading">Tokenized stocks</h1>
        <p className="mt-1 max-w-2xl text-xs text-muted">
          Identified by contract address, never by ticker — B20 metadata is mutable. Reference
          values are informational, not executable prices.
        </p>
      </header>

      <div className="flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor="q">Search assets</label>
        <input
          id="q"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search symbol or name…"
          className="min-h-11 flex-1 rounded-sm border border-border bg-surface px-3 text-sm text-text placeholder:text-muted"
        />
        <button
          onClick={load}
          className="min-h-11 rounded-sm border border-border bg-surface px-4 text-xs text-text hover:bg-surface-2 active:translate-y-px"
        >
          Refresh
        </button>
      </div>

      {error ? (
        <ErrorBox message={error} onRetry={load} />
      ) : loading ? (
        <Skeleton rows={8} />
      ) : (
        <>
          <p className="text-[11px] text-muted" aria-live="polite">
            {filtered.length} of {assets!.length} assets · source{" "}
            <span className="text-accent">{assets![0]?.source}</span> · updated {ageOf(assets![0]?.fetched_at ?? new Date().toISOString())}
          </p>
          <div className="overflow-x-auto rounded-md border border-border bg-surface shadow-1">
            <table className="w-full text-left text-xs">
              <thead className="text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2">Symbol</th>
                  <th className="px-3 py-2">Name</th>
                  <th className="hidden px-3 py-2 md:table-cell">Contract address</th>
                  <th className="px-3 py-2 text-right">Total supply</th>
                </tr>
              </thead>
              <tbody>
                {filtered.slice(0, 100).map((a) => (
                  <tr key={a.contract_address} className="border-t border-border/60 hover:bg-surface-2">
                    <td className="px-3 py-2 font-bold text-heading">{a.symbol}</td>
                    <td className="px-3 py-2">{a.name}</td>
                    <td className="hidden px-3 py-2 font-mono text-[10px] text-muted md:table-cell">
                      {a.contract_address}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {a.total_supply != null ? a.total_supply.toLocaleString(undefined, { maximumFractionDigits: 2 }) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {filtered.length > 100 ? (
            <p className="text-[11px] text-muted">Showing first 100 of {filtered.length}.</p>
          ) : null}
        </>
      )}
    </div>
  );
}
